import os
import pytest

from db_manager import Session, TIManager


@pytest.fixture
def manager(tmp_path):
    """Friss TIManager példány külön teszt-adatbázissal minden teszthez."""
    test_url = os.environ.get("TEST_DATABASE_URL")
    if not test_url:
        db_file = tmp_path / "test_ti_manager.db"
        test_url = f"sqlite:///{db_file}"

    mgr = TIManager(database_url=test_url, create_tables=True)
    yield mgr
    if hasattr(mgr, "session") and mgr.session is not None:
        mgr.session.close()
    if hasattr(Session, "remove"):
        Session.remove()
