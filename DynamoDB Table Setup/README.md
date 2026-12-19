# DynamoDB Table Setup

## Overview

Amazon DynamoDB is used as the database for the Movie Magic Smart Movie Ticket Booking System. It stores user information, movie details, booking records and temporary seat reservations.

**AWS Region:** `ap-southeast-2` (Asia Pacific – Sydney)

**Database:** Amazon DynamoDB

**SDK:** Boto3 (Python AWS SDK)

## 1. DynamoDB Tables

Four DynamoDB tables were created for the application.

| Table Name | Partition Key | Sort Key | Purpose |
|---|---|---|---|
| Users | UserID | None | Stores registered users |
| Movies | Movies | None | Stores movie information |
| Bookings | BookingID | None | Stores confirmed bookings |
| SeatLocks | ShowID | SeatID | Stores temporary seat reservations |

## 2. Global Secondary Indexes

The following Global Secondary Indexes (GSIs) were configured:

### Users Table
- EmailIndex
- Partition Key: Email
- Projection: All

### Bookings Table
- UserEmailIndex
  - Partition Key: UserEmail
  - Sort Key: CreatedAt
  - Projection: All
- ShowIDIndex
  - Partition Key: ShowID
  - Projection: All

These indexes allow the application to retrieve users by email and bookings by user or show.

## 3. SeatLocks Table and TTL

The SeatLocks table uses a composite primary key:
- Partition Key: ShowID
- Sort Key: SeatID

Time to Live (TTL) is enabled using the `ExpiresAt` attribute.

This allows expired temporary seat-lock records to be removed automatically by DynamoDB. The application also checks the expiry time before treating a seat as available.

## 4. Movie Data Upload

The application contains 18 movie records in `movies.json`.

A Python utility script named `upload_movies.py` uses Boto3 to upload the movie records into the Movies table.

The uploaded records were verified using the DynamoDB Explore Table Items console.

## 5. Application Integration

The Flask application connects to DynamoDB using Boto3.

The following operations use DynamoDB:

- User registration and login data retrieval.
- Movie data retrieval.
- Booking creation and retrieval.
- Booking cancellation.
- Temporary seat reservation and release.

## 6. Verification

All four DynamoDB tables were checked through the AWS Management Console.

Screenshots of the tables, records, indexes and TTL configuration are included in the `Screenshots` folder.

## Conclusion

Amazon DynamoDB provides the persistent database storage for Movie Magic. The integration enables the Flask application to manage users, movies, bookings and temporary seat reservations using AWS cloud database services.