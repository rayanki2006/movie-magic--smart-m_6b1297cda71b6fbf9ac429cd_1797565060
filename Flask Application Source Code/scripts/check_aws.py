
import boto3

REGION = "ap-southeast-2"

# Connect to AWS using the existing login credentials
dynamodb = boto3.client(
    "dynamodb",
    region_name=REGION
)

print("Connecting to AWS DynamoDB...\n")

# Check AWS identity
sts = boto3.client("sts", region_name=REGION)
identity = sts.get_caller_identity()

print("AWS Account:", identity["Account"])
print("AWS Identity:", identity["Arn"])

# Check all four tables
tables = ["Users", "Movies", "Bookings", "SeatLocks"]

for name in tables:
    response = dynamodb.describe_table(TableName=name)
    table = response["Table"]

    print("\nTable:", name)
    print("Status:", table["TableStatus"])
    print("Keys:", table["KeySchema"])

    for index in table.get("GlobalSecondaryIndexes", []):
        print("Index:", index["IndexName"], "-", index["IndexStatus"])

print("\nAWS DynamoDB connection successful!")
