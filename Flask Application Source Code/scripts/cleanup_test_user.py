
import boto3
import hashlib
from config import Config

dynamodb = boto3.resource(
    "dynamodb",
    region_name=Config.AWS_REGION
)

table = dynamodb.Table(Config.USERS_TABLE)

email = "movietest@example.com"
user_id = hashlib.sha256(email.encode()).hexdigest()

table.delete_item(
    Key={"UserID": user_id}
)

print("Test user deleted from DynamoDB!")
