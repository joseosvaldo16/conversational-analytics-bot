import os

'''Configuration for the bot application, database, and Azure APIs.
   This repo is public-safe and expects secrets via environment variables.'''
class DefaultConfig:
    """ Bot Configuration """
    APP_ID = os.environ.get("MicrosoftAppId")
    APP_PASSWORD = os.environ.get("MicrosoftAppPassword")
    APP_TYPE = os.environ.get("MicrosoftAppType", "SingleTenant")
    APP_TENANTID = os.environ.get("MicrosoftAppTenantId")
    CONNECTION_NAME = os.environ.get("ConnectionName", "OAuthConnection")

class DatabaseConfig:
    '''Database Configuration'''
    SERVER = os.environ.get("DB_SERVER", "")
    DATABASE = os.environ.get("DB_DATABASE", "")
    USERNAME = os.environ.get("DB_USERNAME", "")
    PASSWORD = os.environ.get("DB_PASSWORD", "")
    DRIVER = os.environ.get("DB_DRIVER", "{ODBC Driver 18 for SQL Server}")
    CONN_STR = f'DRIVER={DRIVER};SERVER={SERVER};PORT=1433;DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'

class AzureConfig:
    '''Azure Configuration''' 
    @classmethod
    def set_environment_variables(cls):
        os.environ.setdefault("OPENAI_API_TYPE", "azure")
        # Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY via environment variables.
