RATES = {"US": 0.08, "EU": 0.20}


def tax_for(region, amount):
    return amount * RATES.get(region, 0.0)