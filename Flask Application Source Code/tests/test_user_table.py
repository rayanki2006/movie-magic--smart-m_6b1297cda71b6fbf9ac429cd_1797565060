
import boto3
import uuid
from config import Config

dynamodb = boto3.resource(
    "dynamodb",
    region_name=Config.AWS_REGION
)

table = dynamodb.Table(Config.USERS_TABLE)

# Create temporary test user
user_id = "TEST-" + uuid.uuid4().hex[:8]
email = "test-" + uuid.uuid4().hex[:8] + "@example.com"

user = {
    "UserID": user_id,
    "Email": email,
    "Name": "Test User",
    "City": "Ballari"
}

# Insert user
table.put_item(Item=user)
print("User inserted successfully!")

# Retrieve user using primary key
response = table.get_item(Key={"UserID": user_id})

print("Retrieved user:")
print(response.get("Item"))

# Delete temporary test user
table.delete_item(Key={"UserID": user_id})
print("Test user deleted successfully!")
