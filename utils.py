def find_key_in_dict(d: dict, target_key: str):
    if target_key in d:
        return d[target_key]
    for k, v in d.items():
        if isinstance(v, dict):
            result = find_key_in_dict(v, target_key)
            if result is not None:
                return result
    return None

def flatten_dict(d: dict, parent_key: str = '', sep: str = '.') -> dict:
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            final_key = new_key.split(sep)[-1]
            items.append((final_key, v))
    return dict(items)