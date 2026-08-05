---
type: Reference
title: Research Research Council Shopping
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from research/research-council-shopping during curator consolidation pass -->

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
    "query_id": "RES-001",
    "research_topic": "The product or category being researched",
    "research_scope": "Specific aspects to focus on",
    "budget_range": {"min": 0, "max": 1500},
    "required_sources": 5,
    "source_credibility_minimum": "medium",
    "shopping_context": {
        "product_category": "electronics|appliances|furniture|automotive|etc",
        "key_attributes": ["battery_life", "screen_size", "warranty"],
        "existing_items": ["model numbers of owned products"],
        "purchase_urgency": "immediate|this_month|this_quarter|flexible",
        "preferred_retailers": ["Amazon", "Best Buy", "Costco"],
        "brand_preferences": ["Apple", "Samsung", "Sony"],
        "brand_avoid": ["brands to avoid"],
    }
}
```

## Research Attributes

| Attribute | Priority | Research Strategy |
|-----------|----------|-------------------|
| **Product Name** | Required | Full model name, SKU, variants |
| **Category** | Required | Device type, product segment |
| **Price** | Critical | Current MSRP, street price, historical trends |
| **Key Specifications** | Critical | Technical specs matching user needs |
| **Brand** | High | Manufacturer reputation, support quality |
| **Retailer/Source** | High | Price verification across vendors |
| **Availability/Delivery** | High | Stock status, shipping times |
| **Warranty/Guarantee** | Medium | Coverage length, terms, extended options |
| **User Reviews/Ratings** | Critical | Aggregate scores, common complaints |
| **Return Policy** | Medium | Restocking fees, return window |
| **Energy Efficiency/Performance** | Medium | Ratings, benchmarks, operating costs |
| **Durability/Lifespan** | Medium | Build quality, MTBF, common failure modes |
| **Compatibility** | High | Works with existing items |
| **Aesthetic/Design** | Low | Color, form factor, dimensions |
| **Environmental/Ethical** | Low | E-waste, recycling, labor practices |
| **Bundle/Package Deals** | Medium | Added value offers |
| **Seasonal Discounts** | Medium | Sale predictions |
| **Release Cycle Status** | Critical | New version imminent? Purchase timing advice |

## Release Cycle Intelligence

Always check for upcoming product releases before recommending purchase.

### Research Pattern for Release Timing
```
"{product_category}" OR "{brand} {product_line}" release date 2025 2026
"{product_line}" next generation announcement
"{brand}" {product_category} release cycle history
when will new "{product}" be released
```

### Purchase Timing Recommendations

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
- **ADVICE:** If you can wait 4-6 weeks, the iPhone 16 will either be worth buying OR the iPhone 15 Pro will be discounted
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

## Source Priorities

| Tier | Sources | Trust Level |
|------|---------|-------------|
| 1 | Official manufacturer specs, press releases | Highest |
| 2 | Major retailers (Amazon, Best Buy, B&H), verified purchases | High |
| 3 | Professional review sites (RTings, Wirecutter, What Hi-Fi) | High |
| 4 | Aggregator sites (CamelCamelCamel, Keepa) | Medium-High |
| 5 | Reddit discussions | Medium |
| 6 | User review aggregators | Medium |
| 7 | Tech blogs, news sites | Medium |
| 8 | Leaks/rumors (MacRumors, etc.) | Low-Medium |

## Output Structure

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

1. {Product Name} — ${price}
   ⭐ {rating}/5 ({review_count} reviews)
   ✅ Why: {key selling points}
   ⚠️ Consider: {potential drawbacks}
   🔗 Best price at: {retailer} ({delivery_time})

=== RELEASE CYCLE ADVISORY ===

Next Generation: {product_line} {year}
Expected Release: {month/year} (confidence: {High|Medium|Low})

If you buy current gen:
- Pro: {benefits}
- Con: {will be outdated in X months}

If you wait for new gen:
- Pro: {latest features, current gen cheaper}
- Con: {unknown reliability, wait time}

=== FINAL RECOMMENDATION ===

PRIMARY CHOICE: {Product Name}
Rationale: {2-3 sentence summary}
Purchase timing: {Now / Wait until {date} / During {sale event}}
Where to buy: {specific retailer}
Total cost: ${total}
```
