def list_items(items, page=1, page_size=10):
    start = (page - 1) * page_size
    return items[start : start + page_size]