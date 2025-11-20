import os

# Database configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'database': os.getenv('DB_NAME', 'tourismdb'),  # Updated default name
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', ''),
    'port': int(os.getenv('DB_PORT', 3306))
}

# Streamlit configuration
STREAMLIT_CONFIG = {
    'page_title': 'Tourism Recommendation System',
    'page_icon': '🌍',
    'layout': 'wide'
}

# Application settings
APP_SETTINGS = {
    'max_recommendations': 10,
    'default_review_status': 'Pending',
    'supported_image_formats': ['jpg', 'jpeg', 'png', 'gif'],
    'max_file_size_mb': 5
}