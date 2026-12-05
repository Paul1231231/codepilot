import re


def slugify(text):
    return text.lower().replace(" ", "-")


def is_valid_email(email):
    return "@" in email