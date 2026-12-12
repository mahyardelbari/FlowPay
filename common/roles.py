def is_admin(user):
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and user.role == "ADMIN"
    )


def is_support_or_admin(user):
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and user.role in ("ADMIN", "SUPPORT")
    )