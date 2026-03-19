import os
from dotenv import load_dotenv
from urllib.parse import quote_plus

load_dotenv()

class DatabaseSettings:
    def __init__(self):
        self.user = os.getenv("POSTGRES_USER")
        self.password = os.getenv("POSTGRES_PASSWORD")
        self.host = os.getenv("POSTGRES_HOST", "localhost")
        self.port = os.getenv("POSTGRES_PORT", "5432")
        self.db_name = os.getenv("POSTGRES_DB")
        
        self._validate()
    
    def _validate(self):
        """驗證必要的配置是否存在"""
        required_fields = {
            'user': self.user,
            'password': self.password,
            'db_name': self.db_name
        }
        
        missing = [k for k, v in required_fields.items() if not v]
        if missing:
            raise ValueError(
                f"Missing required database configuration: {', '.join(missing)}. "
                f"Please check your .env file."
            )
    
    @property
    def database_url(self) -> str:
        """組裝 SQLAlchemy 連線字串，確保所有參數都經過適當編碼"""
        user = quote_plus(self.user)
        password = quote_plus(self.password)
        host = quote_plus(self.host)
        db_name = quote_plus(self.db_name)
        return f"postgresql://{user}:{password}@{host}:{self.port}/{db_name}"    
    
settings = DatabaseSettings()