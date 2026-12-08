"""Sample Python file with various code review issues for testing."""

# This line is too long and should be split into multiple lines for better readability and maintainability according to style guidelines
import json
password = "SecretPassword123"  # Hardcoded secret


def validate_user(user_input):
    # Missing input validation
    query = f"SELECT * FROM users WHERE username = '{user_input}'"  # SQL injection
    return query


def fetch_user_data(user_ids):
    users = []
    for user_id in user_ids:
        # N+1 query pattern
        user = db.query("SELECT * FROM users WHERE id = " + str(user_id))
        users.append(user)
    return users


class UserService:

    def __init__(self):
        self.cache = []  # Global state mutation

    def process_string(self, items):
        result = ""
        for item in items:
            result += str(item)  # String concatenation in loop (O(n^2))
        return result

    def authenticate(self, token):
        if token == "admin_secret_token":  # Hardcoded token
            return True
        return False
