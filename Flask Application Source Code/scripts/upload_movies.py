
import json
import os
import boto3
from config import Config

# Connect to DynamoDB
dynamodb = boto3.resource(
    "dynamodb",
    region_name=Config.AWS_REGION
)

table = dynamodb.Table(Config.MOVIES_TABLE)

# Read movies.json
base_dir = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(base_dir, "movies.json"), encoding="utf-8") as f:
    movies = json.load(f)

print("Uploading movies to DynamoDB...\n")

# Upload each movie
with table.batch_writer() as batch:
    for movie in movies:
        item = movie.copy()

        # DynamoDB partition key
        item["Movies"] = item.pop("id")

        batch.put_item(Item=item)

print(f"\nSuccessfully uploaded {len(movies)} movies!")
