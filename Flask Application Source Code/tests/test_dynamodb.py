
import boto3
from config import Config

# Connect to DynamoDB
dynamodb = boto3.resource(
    "dynamodb",
    region_name=Config.AWS_REGION
)

# Check all four tables
table_names = [
    Config.USERS_TABLE,
    Config.MOVIES_TABLE,
    Config.BOOKINGS_TABLE,
    Config.SEATLOCKS_TABLE
]

print("Checking DynamoDB connection...\n")

for name in table_names:
    table = dynamodb.Table(name)

    try:
        table.load()
        print(f"{name}: CONNECTED ({table.table_status})")
    except Exception as e:
        print(f"{name}: ERROR - {e}")
