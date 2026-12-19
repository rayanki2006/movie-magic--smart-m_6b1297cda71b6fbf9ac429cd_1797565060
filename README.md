# Movie Magic – Smart Movie Ticket Booking System

A movie ticket booking web application built using Python Flask and AWS DynamoDB. Users can browse movies, select cities and showtimes, reserve seats, confirm bookings and manage their booking history.

## Technology Stack

- **Frontend:** HTML, CSS, JavaScript
- **Backend:** Python, Flask
- **Database:** Amazon DynamoDB
- **AWS SDK:** Boto3
- **Security:** Password hashing, CSRF protection and login attempt limiting
- **Deployment:** Gunicorn (deployment configuration)

## Features

- User registration, login and logout.
- Secure password hashing and CSRF protection.
- Session timeout after inactivity.
- Movie browsing and searching by title, city and language.
- Now Showing and Coming Soon movie categories.
- Multiple cities, theatres and showtimes.
- Seat selection with Standard, Premium and Recliner categories.
- Temporary seat reservation with an expiry timer.
- Booking confirmation with ticket price, GST and total amount.
- Booking history with Upcoming, Past and Cancelled filters.
- Booking cancellation subject to the cancellation policy.
- DynamoDB integration for users, movies, bookings and temporary seat locks.

## AWS DynamoDB Tables

The application uses four DynamoDB tables:

| Table | Purpose |
|---|---|
| Users | Stores registered user information |
| Movies | Stores movie information |
| Bookings | Stores confirmed booking records |
| SeatLocks | Stores temporary seat reservations |

The application uses a Global Secondary Index on Users for email lookup and indexes on Bookings for user booking history and show-based booking queries.

The SeatLocks table uses a composite key consisting of ShowID and SeatID. TTL is enabled using ExpiresAt for expired temporary reservations.

## Project Structure

| File / Folder | Purpose |
|---|---|
| app.py | Flask application setup |
| auth.py | Registration, login and profile |
| booking.py | Seat reservation and booking management |
| catalog.py | Movies, cities, theatres and showtimes |
| db.py | Database operations |
| config.py | Application and AWS configuration |
| movies.py | Movie routes and details |
| security.py | Login attempt protection |
| notifications.py | Booking notification functionality |
| movies.json | Original movie data |
| static/ | CSS, JavaScript and images |
| templates/ | HTML templates |
| tests/ | Application and database tests |
| scripts/ | AWS checking, data upload and maintenance utilities |

## Requirements

- Python 3
- AWS account
- AWS CLI
- Amazon DynamoDB tables created in the selected AWS region

## Installation and Setup

### 1. Clone or download the project

Open the project directory in VS Code or PowerShell.

### 2. Create a virtual environment

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Configure the required application settings, including a secure SECRET_KEY.

### 5. Configure AWS credentials

Authenticate using the AWS CLI and ensure the authenticated identity has permission to access the four DynamoDB tables.

```powershell
aws login
```

Use the configured AWS region:

```text
ap-southeast-2
```

### 6. Run the application using DynamoDB

```powershell
$env:MM_STORAGE = "dynamodb"
python app.py
```

Open the application:

http://127.0.0.1:5000

## Uploading Movie Data

The project includes a utility script to upload the movie records from movies.json into DynamoDB.

```powershell
python scripts/upload_movies.py
```

Run this when movie data needs to be uploaded or refreshed.

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

## Future Enhancements

- AWS SNS integration for booking notifications.
- Deployment on Amazon EC2.
- IAM role-based permissions for application access.
- Production-level improvements to booking concurrency and transaction handling.

## Project

**Movie Magic – Smart Movie Ticket Booking System**

Built using Flask, Python, Boto3 and Amazon DynamoDB.