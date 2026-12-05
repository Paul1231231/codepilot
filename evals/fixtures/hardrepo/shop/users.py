from dataclasses import dataclass


@dataclass
class User:
    id: int
    email: str


def serialize(user):
    return {"id": user.id, "email": user.email}


def create_user(id, email):
    return User(id=id, email=email)