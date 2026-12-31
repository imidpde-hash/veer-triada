"""Demo target: a tiny shop with one calculation, one decision and one part that is not logic."""


def total(price, count, discount):
    if price < 0 or count < 0 or not 0 <= discount <= 100:
        raise ValueError
    return price * count - price * count * discount // 100


def free_shipping(member, amount, abroad):
    return not abroad and (member or amount >= 10000)


def save(path, amount):
    with open(path, "w") as handle:
        handle.write(str(amount))
