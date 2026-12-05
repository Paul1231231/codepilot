from shop.tax import tax_for


def order_total(items, region, discount_percent=0):
    subtotal = sum(item["price"] * item["qty"] for item in items)
    discounted = subtotal - subtotal * discount_percent / 100
    return round(discounted + tax_for(region, subtotal), 2)