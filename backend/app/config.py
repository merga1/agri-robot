from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str = "sqlite:///./dev.db"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_tls_ca_cert: str = ""
    influx_url: str = "http://localhost:8086"
    influx_token: str = ""
    influx_org: str = "agri"
    influx_bucket: str = "sensors"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    fcm_credentials_file: str = ""
    max_drive_speed: float = 1.0
    soil_node_offline_seconds: int = 900
    auto_create_tables: bool = True

    model_config = {"env_file": ".env"}

settings = Settings()
