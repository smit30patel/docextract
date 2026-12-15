def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_url_gets_psycopg_driver():
    from app.config import Settings

    neon = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"
    assert Settings(database_url=neon).database_url.startswith("postgresql+psycopg://u:p@")
    assert Settings(database_url="postgres://u:p@h/db").database_url == (
        "postgresql+psycopg://u:p@h/db"
    )
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


def test_cors_origins_tolerate_pasted_formatting():
    from app.config import Settings

    s = Settings(cors_origins=' "https://a.vercel.app/" , https://b.example.com/,, ')
    assert s.cors_origin_list == ["https://a.vercel.app", "https://b.example.com"]
