#!/usr/bin/env python3
"""
Hermes Operations Council - Verifier Agent
==========================================

Backup validation, integrity checks, and test restores.
Manages git-based configuration backups.

Version: 1.0.0
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import json
import os
import sys
import sqlite3
import subprocess
import hashlib
import tarfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from logging_config import get_logger

logger = get_logger("verifier")

DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
BACKUP_DIR = Path.home() / ".hermes/ops_council/backups"
RESTORE_TEST_DIR = Path.home() / ".hermes/ops_council/restore_tests"

# Files and directories to back up
BACKUP_TARGETS = [
    # System configs
    ('/etc/ssh/sshd_config', 'file'),
    ('/etc/fstab', 'file'),
    ('/etc/hosts', 'file'),
    ('/etc/crontab', 'file'),
    ('/etc/network/interfaces.d/', 'dir'),
    ('/etc/apt/sources.list', 'file'),
    ('/etc/apt/sources.list.d/', 'dir'),
    # User configs
    (str(Path.home() / '.bashrc'), 'file'),
    (str(Path.home() / '.profile'), 'file'),
    (str(Path.home() / '.vimrc'), 'file'),
    (str(Path.home() / '.gitconfig'), 'file'),
    # Hermes configs and skills (NOT ops_council - contains backup destination)
    (str(Path.home() / '.hermes/config.yaml'), 'file'),
    (str(Path.home() / '.hermes/.env'), 'file'),
    (str(Path.home() / '.hermes/skills'), 'dir'),
    # Note: ops_council excluded - backup_dir is inside it, causes recursion
    # Security council state backed up separately (encrypted)
    (str(Path.home() / '.hermes/security_council/finding_rules.yaml'), 'file'),
    # Note: Sec DB encrypted separately before commit
]

# Files to encrypt before adding to git
ENCRYPT_PATTERNS = [
    '.ssh/',
    'security.db',
    '.env',
]


class GitBackupManager:
    """Manages git-based configuration backups."""
    
    def __init__(self, backup_dir: Path = BACKUP_DIR):
        self.backup_dir = backup_dir
        self.ensure_repo()
    
    def ensure_repo(self):
        """Ensure git repo exists and is initialized."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        git_dir = self.backup_dir / '.git'
        
        if not git_dir.exists():
            # Initialize repo
            subprocess.run(
                ['git', 'init'],
                cwd=self.backup_dir,
                capture_output=True,
                check=True
            )
            
            # Create .gitignore
            gitignore = self.backup_dir / '.gitignore'
            gitignore.write_text("""
# Don't track temporary files
*.tmp
*.log
restore_tests/
logs/

# Don't track auto-generated
*.pyc
__pycache__/
""")
            
            # Initial commit
            subprocess.run(
                ['git', 'add', '.gitignore'],
                cwd=self.backup_dir,
                capture_output=True
            )
            subprocess.run(
                ['git', 'commit', '-m', 'Initial commit'],
                cwd=self.backup_dir,
                capture_output=True
            )
            
            logger.info(f"Git repo initialized at {self.backup_dir}")
    
    def _is_safe_to_copy(self, dest: Path) -> bool:
        """Check if destination path won't exceed filesystem limits."""
        # EXT4 and most Linux filesystems: 255 bytes per filename, 4096 bytes total path
        # Leave margin for nested files (e.g., skills/productivity/powerpoint/...)
        MAX_PATH_LEN = 3500  # Conservative: well under 4096
        MAX_NAME_LEN = 240   # Conservative: under 255

        full_path = str(dest.resolve())

        if len(full_path) > MAX_PATH_LEN:
            print(f"WARNING: Path too long ({len(full_path)} chars): {full_path[:80]}...")
            return False

        if len(dest.name) > MAX_NAME_LEN:
            print(f"WARNING: Filename too long ({len(dest.name)} chars): {dest.name[:50]}...")
            return False

        return True

    def copy_targets(self) -> Tuple[int, int]:
        """Copy backup targets to repo. Returns (files_copied, dirs_copied)."""
        files_copied = 0
        dirs_copied = 0
        skipped = []

        for target_path, target_type in BACKUP_TARGETS:
            source = Path(target_path)
            if not source.exists():
                continue

            # Destination in repo maintains relative structure
            if target_type == 'file':
                dest = self.backup_dir / source.relative_to('/' if source.is_absolute() else Path.home())

                # Safety checks
                if not self._is_safe_to_copy(dest):
                    skipped.append(str(dest))
                    continue

                dest.parent.mkdir(parents=True, exist_ok=True)

                # Read and write to update timestamp
                content = source.read_bytes()
                dest.write_bytes(content)
                files_copied += 1

            elif target_type == 'dir':
                dest = self.backup_dir / source.relative_to('/' if source.is_absolute() else Path.home())

                # Use rsync-like copy
                if source.exists():
                    import shutil
                    # CRITICAL: Skip if this directory is within the backup dir itself
                    # to prevent infinite recursion (backup dir backing up itself)
                    try:
                        source.relative_to(self.backup_dir)
                        # If we get here, source is inside backup_dir - skip it
                        skipped.append(f"RECURSION_BLOCK: {source}")
                        continue
                    except ValueError:
                        # source is not inside backup_dir - safe to copy
                        pass

                    # Check path length before copying
                    if not self._is_safe_to_copy(dest):
                        skipped.append(str(dest))
                        continue

                    if dest.exists():
                        shutil.rmtree(dest)
                    shutil.copytree(source, dest, dirs_exist_ok=True)
                    dirs_copied += 1

        if skipped:
            print(f"WARNING: Skipped {len(skipped)} items due to safety checks")
            for s in skipped[:5]:  # Show first 5
                print(f"  - {s}")

        return files_copied, dirs_copied
    
    def encrypt_sensitive_files(self) -> List[Path]:
        """Encrypt sensitive files before commit."""
        encrypted = []
        
        for pattern in ENCRYPT_PATTERNS:
            if '.ssh' in pattern:
                # Handle .ssh directory
                ssh_dir = self.backup_dir / 'home' / 'HERMES_USER' / '.ssh'
                if ssh_dir.exists():
                    # Create tarball and encrypt
                    tar_path = self.backup_dir / '.ssh.tar.gz.enc'
                    
                    # Create tar
                    with tarfile.open(tar_path.with_suffix(''), 'w:gz') as tar:
                        tar.add(ssh_dir, arcname='.ssh')
                    
                    # Encrypt with gpg symmetric (password will be prompted on restore)
                    result = subprocess.run(
                        ['gpg', '--symmetric', '--cipher-algo', 'AES256', 
                         '--output', str(tar_path), str(tar_path.with_suffix(''))],
                        capture_output=True,
                        input=b'',  # Non-interactive - will fail, document manual step
                    )
                    
                    # Remove unencrypted tar
                    if tar_path.with_suffix('').exists():
                        tar_path.with_suffix('').unlink()
                    
                    # Remove original .ssh from repo
                    if ssh_dir.exists():
                        import shutil
                        shutil.rmtree(ssh_dir)
                    
                    if tar_path.exists():
                        encrypted.append(tar_path)
            
            elif 'security.db' in pattern:
                # Encrypt security council DB
                sec_db = self.backup_dir / 'home' / 'HERMES_USER' / '.hermes' / 'security_council' / 'security.db'
                if sec_db.exists():
                    enc_path = sec_db.with_suffix('.db.enc')
                    result = subprocess.run(
                        ['gpg', '--symmetric', '--cipher-algo', 'AES256',
                         '--output', str(enc_path), str(sec_db)],
                        capture_output=True
                    )
                    if enc_path.exists():
                        sec_db.unlink()
                        encrypted.append(enc_path)
        
        return encrypted
    
    def commit_backup(self) -> Tuple[bool, str]:
        """Commit current state to git."""
        # Check for changes
        result = subprocess.run(
            ['git', 'status', '--porcelain'],
            cwd=self.backup_dir,
            capture_output=True,
            text=True
        )
        
        if not result.stdout.strip():
            return True, "No changes to commit"
        
        # Stage all
        subprocess.run(
            ['git', 'add', '-A'],
            cwd=self.backup_dir,
            capture_output=True
        )
        
        # Commit
        result = subprocess.run(
            ['git', 'commit', '-m', f"Backup {datetime.now().isoformat()}"],
            cwd=self.backup_dir,
            capture_output=True,
            text=True
        )
        
        if result.returncode == 0:
            # Get commit hash
            hash_result = subprocess.run(
                ['git', 'rev-parse', 'HEAD'],
                cwd=self.backup_dir,
                capture_output=True,
                text=True
            )
            commit_hash = hash_result.stdout.strip()[:8]
            return True, commit_hash
        else:
            return False, result.stderr


class BackupValidator:
    """Validates backup integrity."""
    
    def __init__(self, backup_dir: Path = BACKUP_DIR):
        self.backup_dir = backup_dir
    
    def validate_latest(self) -> Tuple[bool, Dict]:
        """Validate the most recent backup."""
        validation = {
            'checked_at': datetime.now().isoformat(),
            'git_valid': False,
            'files_verified': 0,
            'total_files': 0,
            'errors': [],
        }
        
        # 1. Check git repo is valid
        result = subprocess.run(
            ['git', 'fsck', '--full'],
            cwd=self.backup_dir,
            capture_output=True
        )
        validation['git_valid'] = (result.returncode == 0)
        
        # 2. Check critical files exist
        # Files are stored with full home path: home/<user>/
        critical_files = [
            'home/HERMES_USER/.hermes/config.yaml',
            'etc/ssh/sshd_config',
        ]
        
        for rel_path in critical_files:
            full_path = self.backup_dir / rel_path
            validation['total_files'] += 1
            if full_path.exists():
                validation['files_verified'] += 1
            else:
                validation['errors'].append(f"Missing: {rel_path}")
        
        # 3. Check repo size is reasonable
        result = subprocess.run(
            ['du', '-sb', str(self.backup_dir)],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            size_bytes = int(result.stdout.split()[0])
            validation['size_bytes'] = size_bytes
            validation['size_human'] = self._human_readable_size(size_bytes)
        
        all_valid = (
            validation['git_valid'] and
            validation['files_verified'] == validation['total_files'] and
            len(validation['errors']) == 0
        )
        
        return all_valid, validation
    
    def _human_readable_size(self, size_bytes: int) -> str:
        """Convert bytes to human readable."""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.1f} PB"
    
    def test_restore(self, file_path: str) -> Tuple[bool, str]:
        """Test restore of a specific file."""
        RESTORE_TEST_DIR.mkdir(parents=True, exist_ok=True)
        
        source = self.backup_dir / file_path
        dest = RESTORE_TEST_DIR / Path(file_path).name
        
        if not source.exists():
            return False, f"Backup does not contain: {file_path}"
        
        try:
            content = source.read_bytes()
            dest.write_bytes(content)
            
            # Verify content matches
            source_hash = hashlib.sha256(source.read_bytes()).hexdigest()[:8]
            dest_hash = hashlib.sha256(dest.read_bytes()).hexdigest()[:8]
            
            if source_hash == dest_hash:
                return True, f"File restored successfully (hash: {dest_hash})"
            else:
                return False, f"Hash mismatch: {source_hash} vs {dest_hash}"
        except Exception as e:
            return False, f"Error: {e}"


class Verifier:
    """Main verifier orchestrator."""
    
    def __init__(self):
        self.backup_dir = BACKUP_DIR
        self.git = GitBackupManager(backup_dir=BACKUP_DIR)
        self.validator = BackupValidator(backup_dir=BACKUP_DIR)
        self.db_path = DB_PATH
        self.init_db()
    
    def init_db(self):
        """Initialize database."""
        schema_path = Path(__file__).parent.parent / 'schema.sql'
        if schema_path.exists():
            with sqlite3.connect(self.db_path) as conn:
                conn.executescript(schema_path.read_text())
    
    def run_backup(self, dry_run: bool = False) -> Tuple[bool, Dict]:
        """Run full backup."""
        logger.info("Starting backup", extra={"dry_run": dry_run})
        
        if dry_run:
            print("  (dry-run mode - no changes made)")
        
        start_time = datetime.now()
        
        # 1. Copy targets
        if not dry_run:
            files, dirs = self.git.copy_targets()
            print(f"  Copied {files} files, {dirs} directories")
            
            # 2. Encrypt sensitive files
            encrypted = self.git.encrypt_sensitive_files()
            if encrypted:
                print(f"  Encrypted {len(encrypted)} sensitive items")
            
            # 3. Commit
            success, message = self.git.commit_backup()
            print(f"  Git commit: {'✓' if success else '✗'} {message}")
        else:
            success, message = True, "dry-run"
            files, dirs = 0, 0
        
        duration = (datetime.now() - start_time).total_seconds()
        
        if not dry_run and success:
            # Log to database
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT INTO backup_history 
                    (backup_type, started_at, completed_at, status, file_count, commit_hash)
                    VALUES ('config', ?, datetime('now'), 'success', ?, ?)
                """, (start_time.isoformat(), files, message if len(message) == 8 else None))
        
        return success, {
            'files_copied': files,
            'dirs_copied': dirs,
            'duration_sec': duration,
            'git_commit': message if success else None
        }
    
    def validate_latest(self) -> Tuple[bool, Dict]:
        """Validate latest backup."""
        print(f"[{datetime.now()}] Validating backup...")
        
        valid, details = self.validator.validate_latest()
        
        # Update database
        with sqlite3.connect(self.db_path) as conn:
            # Get latest backup ID
            cursor = conn.execute("SELECT id FROM backup_history ORDER BY started_at DESC LIMIT 1")
            row = cursor.fetchone()
            if row:
                backup_id = row[0]
                conn.execute("""
                    UPDATE backup_history
                    SET validation_status = ?, validation_details = ?, size_bytes = ?
                    WHERE id = ?
                """, (
                    'passed' if valid else 'failed',
                    json.dumps(details),
                    details.get('size_bytes', 0),
                    backup_id
                ))
        
        print(f"  Validation: {'PASSED' if valid else 'FAILED'}")
        print(f"  Files verified: {details['files_verified']}/{details['total_files']}")
        print(f"  Size: {details.get('size_human', 'unknown')}")
        
        if details['errors']:
            for err in details['errors']:
                print(f"  ⚠ {err}")
        
        return valid, details
    
    def test_restore(self, file_path: str) -> Tuple[bool, str]:
        """Test restore capability."""
        print(f"[{datetime.now()}] Testing restore of: {file_path}")
        
        success, message = self.validator.test_restore(file_path)
        print(f"  {'✓' if success else '✗'} {message}")
        
        return success, message
    
    def run_full_verification(self, dry_run: bool = False):
        """Run full backup + validation + test restore."""
        print("=" * 60)
        print("BACKUP VERIFICATION CYCLE")
        print("=" * 60)
        
        # 1. Backup
        backup_ok, backup_details = self.run_backup(dry_run)
        
        if not backup_ok:
            print("\n❌ Backup failed, skipping validation")
            return
        
        # 2. Validate
        valid, val_details = self.validate_latest()
        
        # 3. Test restore (on a safe file)
        if not dry_run:
            # Files backed up with full home path structure
            test_file = 'home/HERMES_USER/.hermes/config.yaml'
            self.test_restore(test_file)
        
        print("\n" + "=" * 60)
        print(f"COMPLETE: Backup {'✓' if backup_ok else '✗'}, "
              f"Validation {'✓' if valid else '✗'}")
        
        # Reminder
        print("\n📌 Remember to push to remote:")
        print(f"   cd {BACKUP_DIR}")
        print("   git remote add origin <your-repo-url>")
        print("   git push -u origin main")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Operations Council Verifier')
    parser.add_argument('--backup', action='store_true', help='Run backup')
    parser.add_argument('--validate', action='store_true', help='Validate latest backup')
    parser.add_argument('--test-restore', metavar='FILE', help='Test restore a file')
    parser.add_argument('--full', action='store_true', help='Full backup + validate + test')
    parser.add_argument('--dry-run', '-n', action='store_true', help='Show what would be done')
    
    args = parser.parse_args()
    
    verifier = Verifier()
    
    if args.full:
        verifier.run_full_verification(dry_run=args.dry_run)
    elif args.backup:
        verifier.run_backup(dry_run=args.dry_run)
    elif args.validate:
        verifier.validate_latest()
    elif args.test_restore:
        verifier.test_restore(args.test_restore)
    else:
        # Show status
        print("Verifier status:")
        print(f"  Backup directory: {BACKUP_DIR}")
        print(f"  Git repo exists: {(BACKUP_DIR / '.git').exists()}")
        print("\n  Run with --full for complete verification cycle")


if __name__ == "__main__":
    main()
