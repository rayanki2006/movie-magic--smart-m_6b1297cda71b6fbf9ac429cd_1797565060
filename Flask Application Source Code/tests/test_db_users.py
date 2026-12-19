import db

# Test user creation
user = db.create_user(
    "Movie Test",
    "movietest@example.com",
    "test_password_hash",
    "Ballari"
)

print("Created:", user)

# Test retrieving user
found = db.get_user("movietest@example.com")
print("Retrieved:", found)

# Test updating user
updated = db.update_user(
    "movietest@example.com",
    "Updated Movie Test",
    "Bengaluru"
)

print("Updated:", updated)