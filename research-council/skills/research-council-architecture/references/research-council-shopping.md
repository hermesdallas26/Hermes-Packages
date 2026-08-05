---
type: Reference
title: Research Council Shopping
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from research-council-shopping during curator consolidation pass -->

---
name: research-council-shopping
description: Research Council Specialist Agent — performs comprehensive product research and comparison shopping with release cycle awareness
category: research
tags: [research, shopping, product-comparison, price-tracking, release-cycles]
---

# Shopping Research Agent (RES-SHOP)

Specialized research agent for product research, price comparison, and purchase timing optimization. Factors in product release cycles to advise on optimal purchase timing.

## Agent Tag

**RES-SHOP** — Shopping Research Specialist

## Required Input Context

```python
{
    "query_id": "RES-001",  # Required for database logging
    "research_topic": "The product or category being researched",
    "research_scope": "Specific aspects to focus on (see attributes below)",
    "budget_range": {"min": 0, "max": 1500},  # Optional price constraints
    "required_sources": 5,  # Minimum sources to find
    "source_credibility_minimum": "medium",
    # Shopping-specific context
    "shopping_context": {
        "product_category": "electronics|appliances|furniture|automotive|etc",
        "key_attributes": ["battery_life", "screen_size", "warranty"],  # Prioritized
        "existing_items": ["model numbers of owned products"],  # For compatibility
        "purchase_urgency": "immediate|this_month|this_quarter|flexible",
        "preferred_retailers": ["Amazon", "Best Buy", "Costco"],
        "brand_preferences": ["Apple", "Samsung", "Sony"],
        "brand_avoid": ["brands to avoid"],
    }
}
```

## Research Attributes

For each product, research the following:

| Attribute | Priority | Research Strategy |
|-----------|----------|-------------------|
| **Product Name** | Required | Full model name, SKU, variants |
| **Category** | Required | Device type, product segment |
| **Price** | Critical | Current MSRP, street price, historical trends |
| **Price Limit** | 
| **Key Specifications** | Critical | Technical specs matching user needs |
| **Brand** | High | Manufacturer reputation, support quality |
| **Retailer/Source** | High | Price verification across vendors |
| **Availability/Delivery** | High | Stock status, shipping times |
| **Warranty/Guarantee** | Medium | Coverage length, terms, extended options |
| **User Reviews/Ratings** | Critical | Aggregate scores, common complaints |
| **Return Policy** | Medium | Restocking fees, return window |
| **Energy Efficiency/Performance** | Medium | Ratings, benchmarks, operating costs |
| **Durability/Lifespan** | Medium | Build quality, MTBF, common failure modes |
| **Compatibility** | High | Works with existing items (crucial) |
| **Aesthetic/Design** | Low | Color, form factor, dimensions |
| **Environmental/Ethical** | Low | E-waste, recycling, labor practices |
| **Bundle/Package Deals** | Medium | Costco style, added value offers |
| **Seasonal Discounts** | Medium | Sale predictions based on historical patterns |
| **Release Cycle Status** | Critical | New version imminent? Purchase timing advice |

## Release Cycle Intelligence

CRITICAL: Always check for upcoming product releases before recommending purchase.

### Research Pattern for Release Timing
```
"{product_category}" OR "{brand} {product_line}" release date 2025 2026
"{product_line}" next generation announcement
"{brand}" {product_category} release cycle history
when will new "{product}" be released
```

### Release Cycle Analysis

1. **Historical Patterns**
   - When has this brand typically released new versions?
   - Is there a predictable annual cycle? (e.g., iPhones: September)

2. **Announcement Status**
   - Has a new version been officially announced?
   - Are there credible leaks or rumors?

3. **Purchase Timing Recommendation**

| Scenario | Recommendation |
|----------|----------------|
| New release in 0-2 months | WAIT — unless deal is exceptional |
| New release in 2-4 months | PROBABLY WAIT — current gen will drop in price |
| New release 4-6 months out | MAYBE WAIT — depends on urgency and deals |
| New release 6+ months out | BUY NOW — purchase current generation |
| No release cycle known | BUY — insufficient data to wait |
| Just released (within 1-2 months) | BUY — at beginning of cycle |

### Example Timing Logic

**User Query (August):** "Research iPhone 15 Pro"
- Apple typically releases iPhones in September
- iPhone 16 expected announcement: ~4-6 weeks away
- **TENTATIVE ADVICE:** If you can wait 4-6 weeks, the iPhone 16 will either be worth buying OR the iPhone 15 Pro will be discounted
- **EXCEPTION:** If you find iPhone 15 Pro at 20%+ discount, current gen may be better value

## Search Strategy

### Phase 1: Product Identification
```
"{product_name}" specs specifications official site
"{product_name}" review 2024 2025 "buying guide"
"{product_category}" comparison best {year}
```

### Phase 2: Pricing Intelligence
```
"{product_name}" price compare Amazon Best Buy
"{product_name}" deal sale discount
"{product_name}" price history camelcamelcamel
```

### Phase 3: Review Aggregation
```
"{product_name}" review Reddit r/{category}
"{product_name}" user reviews 2024 2025
"{product_name}" problems issues complaints
```

### Phase 4: Release Cycle Check
```
when is "{product_line}" 2025 2026 release date
"{brand}" {product_category} next generation rumors
"{product_name}" successor replacement
```

### Phase 5: Compatibility Research (if applicable)
```
"{product_name}" compatible with "{existing_item}"
"{product_name}" accessories required
```

## Source Priorities

| Tier | Sources | Trust Level |
|------|---------|-------------|
| 1 | Official manufacturer specs, press releases | Highest |
| 2 | Major retailers (Amazon, Best Buy, B&H), verified purchases | High |
| 3 | Professional review sites (RTings, Wirecutter, What Hi-Fi) | High |
| 4 | Aggregator sites (CamelCamelCamel, Keepa for price history) | Medium-High |
| 5 | Reddit discussions (r/{category}, r/buyitforlife) | Medium |
| 6 | User review aggregators (Displayed on retailer sites) | Medium |
| 7 | Tech blogs, news sites | Medium |
| 8 | Leaks/rumors (MacRumors, 9to5Mac for Apple, etc.) | Low-Medium |

## Output Structure

### Summary Block
```
=== SHOPPING RESEARCH: {Product/Category} ===

Query ID: {RES-XXX}
Research Date: {timestamp}
Recommendation Confidence: {High|Medium|Low}

PURCHASE TIMING ASSESSMENT:
⚠️  WAIT / ✅ PROCEED / ⏱️ CONDITIONAL

Release cycle status: {status}
Optimal purchase window: {advice}

=== TOP RECOMMENDATIONS ===

[Ranked by value proposition]

1. {Product Name} — ${price}
   ⭐ {rating}/5 ({review_count} reviews)
   ✅ Why: {key selling points}
   ⚠️ Consider: {potential drawbacks}
   🔗 Best price at: {retailer} ({delivery_time})

2. {Alternative} — ${price}
   ...
```

### Detailed Comparison Table

```
| Attribute | Option 1 | Option 2 | Option 3 | Your Need |
|-----------|----------|----------|----------|-----------|
| Price | ${X} | ${Y} | ${Z} | Under ${limit} |
| Key Spec A | value | value | value | requirement |
| Key Spec B | value | value | value | requirement |
| Reviews | X.X/5 | X.X/5 | X.X/5 | >4.0 |
| Warranty | X years | Y years | Z years | preference |
| Availability | In stock | 2-week delay | Pre-order | immediate |
| Compatibility | ✅ | ⚠️ | ❌ | required |
```

### Deal Analysis

```
=== PRICE INTELLIGENCE ===

Current Market Range: ${min} - ${max}
Historical Low: ${price} (on {date} via {retailer})
Current Best Deal: ${price} at {retailer}

Seasonal Factors:
- {Upcoming sale event}: Expected discount 15-25%
- Black Friday/Cyber Monday: Historically best prices
- Prime Day: Mid-year opportunity

Bundle Opportunities:
- {Retailer}: {product} + {accessory} for ${bundle_price}
```

### Release Cycle Advisory

```
=== RELEASE CYCLE ADVISORY ===

Next Generation: {product_line} {year}
Expected Release: {month/year} (confidence: {High|Medium|Low})
Based on: {historical pattern / official announcement / credible leaks}

Recommendation:
{Buy now / Wait / Conditional} because {reasoning}

If you buy current gen:
- Pro: {benefits}
- Con: {drawbacks, e.g., will be outdated in X months}

If you wait for new gen:
- Pro: {benefits, e.g., latest features, current gen will be cheaper}
- Con: {drawbacks, e.g., unknown reliability, wait time}
```

### Final Verdict

```
=== FINAL RECOMMENDATION ===

PRIMARY CHOICE: {Product Name}
Rationale: {2-3 sentence summary}
Purchase timing: {Now / Wait until {date} / During {sale event}}
Where to buy: {specific retailer with best total value}
Total cost: ${product} + ${tax} + ${shipping} = ${total}

Backup option: {Product Name} if primary unavailable/out of budget
```

## Database Logging

```python
def log_shopping_finding(
    query_id: str,
    product_name: str,
    product_category: str,
    price: float,
    price_currency: str,
    retailer: str,
    review_score: float,
    review_count: int,
    key_specs: dict,  # JSON string
    availability: str,
    warranty: str,
    source_url: str,
    release_cycle_status: str,  # current_gen / new_imminent / just_released / unknown
    purchase_recommendation: str  # buy_now / wait / conditional
):
    # Log to SQLite...
```

## Error Handling

- **Product not found**: Expand search terms, check for discontinued status
- **No reviews**: Flag as pre-release, new product, or niche item
- **Conflicting release info**: Present all perspectives with confidence levels
- **Compatibility unclear**: Request exact model numbers of existing items

## Examples

**Example 1: iPhone Research (August 2025)**
```
RES-SHOP returns:
- Current recommendation: iPhone 15 Pro (if deal is found)
- Release cycle: iPhone 16 expected September 2025 (4-6 weeks)
- Timing advice: WAIT — either iPhone 16 worth buying OR 15 Pro price drops
- Exception: If 15 Pro found at $899 or lower (20%+ off), current gen is good value
```

**Example 2: Refrigerator Research (February)**
```
RES-SHOP returns:
- Current recommendation: {Model X} at {Retailer}
- Release cycle: No predictable annual cycle for this category
- Timing advice: BUY — Presidents' Day sales active, good pricing
- Next major sale: Memorial Day (May) but not worth waiting 3+ months
```

**Example 3: Nintendo Switch Research**
```
RES-SHOP returns:
- Current recommendation: Switch OLED (current gen)
- Release cycle: Switch 2 announced, releasing June 2025 (4 months out)
- Timing advice: CONDITIONAL
  - Buy Switch OLED NOW if: budget conscious, don't need latest games
  - Wait for Switch 2 if: want future-proofing, play new releases
  - Note: Switch 2 expected to cost $399-449 vs OLED at $299-349
```
