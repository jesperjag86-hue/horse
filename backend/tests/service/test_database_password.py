from service.settings import RunServiceSettings


def test_the_password_comes_from_the_projects_env_not_the_url():
    s = RunServiceSettings.from_env({"DATABASE_URL": "postgresql://horse@horse-db:5432/horse",
                                     "HORSE_DB_PASSWORD": "s3cret/@x"})
    assert s.database_password == "s3cret/@x"
    assert s.database() == "postgresql://horse:s3cret%2F%40x@horse-db:5432/horse"  # URL-safe


def test_database_password_wins_and_a_url_with_its_own_password_is_kept():
    env = {"DATABASE_URL": "postgresql://horse:inline@db/horse", "DATABASE_PASSWORD": "a", "HORSE_DB_PASSWORD": "b"}
    s = RunServiceSettings.from_env(env)
    assert s.database_password == "a" and s.database() == "postgresql://horse:inline@db/horse"


def test_sqlite_and_no_password_are_unchanged():
    assert RunServiceSettings().database() == "sqlite:///.runs-data/runs.db"
    url = "postgresql://horse@db/horse"
    assert RunServiceSettings.from_env({"DATABASE_URL": url}).database() == url
