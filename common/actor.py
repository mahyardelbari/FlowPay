def normalize_actor(actor):
    if actor is None:
        return None

    if not getattr(actor, "is_authenticated", False):
        return None

    return actor