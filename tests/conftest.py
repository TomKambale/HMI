import pytest
from django.test import Client

from services.roles import ADMIN, EDITOR, VIEWER
from tests.factories import UserFactory


@pytest.fixture
def admin(db):
    return UserFactory(username="ada", role=ADMIN)


@pytest.fixture
def editor(db):
    return UserFactory(username="eddie", role=EDITOR)


@pytest.fixture
def viewer(db):
    return UserFactory(username="vera", role=VIEWER)


@pytest.fixture
def client_for():
    """client_for(user) returns a logged-in test client."""

    def login(user):
        client = Client()
        client.force_login(user)
        return client

    return login
