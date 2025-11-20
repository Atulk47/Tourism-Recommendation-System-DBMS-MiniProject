import mysql.connector
from mysql.connector import Error, pooling
import pandas as pd
import streamlit as st
from typing import Optional, List, Dict, Any
import os
from datetime import datetime
import time
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class TourismDatabaseConnector:
    def __init__(self):
        self.connection = None
        self.cursor = None
        self.connection_pool = None
        self.max_retries = 3
        self.retry_delay = 1
        
        # Database configuration - UPDATE YOUR PASSWORD HERE
        self.DB_CONFIG = {
            'host': 'localhost',
            'database': 'tourismdb',
            'user': 'root',
            'password': 'infinitystone@5',  # <<<< ADD YOUR MYSQL PASSWORD HERE
            'port': 3306,
            'charset': 'utf8mb4',
            'autocommit': True,
            'raise_on_warnings': True,
            'sql_mode': 'TRADITIONAL',
            'connection_timeout': 60,
            'buffered': True
        }
        
        # Initialize connection pool for better stability
        self.init_connection_pool()
        self.auto_connect()
    
    def init_connection_pool(self):
        """Initialize connection pool for better connection management"""
        try:
            pool_config = self.DB_CONFIG.copy()
            pool_config.update({
                'pool_name': 'tourism_pool',
                'pool_size': 5,
                'pool_reset_session': True
            })
            
            self.connection_pool = mysql.connector.pooling.MySQLConnectionPool(**pool_config)
            logger.info("Connection pool initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize connection pool: {e}")
            self.connection_pool = None
    
    def get_connection(self):
        """Get connection from pool or create new one"""
        try:
            if self.connection_pool:
                return self.connection_pool.get_connection()
            else:
                return mysql.connector.connect(**self.DB_CONFIG)
        except Exception as e:
            logger.error(f"Failed to get connection: {e}")
            return None
    
    def auto_connect(self):
        """Automatically connect using stored credentials"""
        for attempt in range(self.max_retries):
            try:
                self.connection = self.get_connection()
                if self.connection and self.connection.is_connected():
                    self.cursor = self.connection.cursor(dictionary=True, buffered=True)
                    logger.info(f"Database connected successfully on attempt {attempt + 1}")
                    return True
                    
            except Error as e:
                logger.error(f"Connection attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
                    self.retry_delay *= 2  # Exponential backoff
                else:
                    st.error(f"❌ Auto-connection failed after {self.max_retries} attempts: {e}")
                    st.error("💡 Please check your database credentials in database_connector.py")
                    
        return False
    
    def is_connected(self):
        """Check if database is connected with ping test"""
        try:
            if self.connection and self.connection.is_connected():
                self.connection.ping(reconnect=True, attempts=3, delay=1)
                return True
            return False
        except Exception as e:
            logger.error(f"Connection check failed: {e}")
            return False
    
    def ensure_connection(self):
        """Ensure we have a valid connection, reconnect if necessary"""
        if not self.is_connected():
            logger.info("Connection lost, attempting to reconnect...")
            return self.auto_connect()
        return True
    
    def reconnect(self):
        """Attempt to reconnect to database"""
        try:
            if self.connection:
                self.connection.close()
        except:
            pass
        
        self.connection = None
        self.cursor = None
        return self.auto_connect()
    
    def disconnect(self):
        """Close database connection safely"""
        try:
            if self.cursor:
                self.cursor.close()
            if self.connection and self.connection.is_connected():
                self.connection.close()
            logger.info("Database disconnected successfully")
        except Exception as e:
            logger.error(f"Error during disconnect: {e}")
    
    def execute_query_safe(self, query: str, params: tuple = None) -> Optional[List[Dict]]:
        """Execute SELECT query with connection retry logic"""
        for attempt in range(self.max_retries):
            try:
                if not self.ensure_connection():
                    continue
                
                if params:
                    self.cursor.execute(query, params)
                else:
                    self.cursor.execute(query)
                
                result = self.cursor.fetchall()
                return result
                
            except Error as e:
                logger.error(f"Query attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(1)
                    self.reconnect()
                else:
                    st.error(f"Query execution failed: {e}")
                    return None
        return None
    
    def execute_query(self, query: str, params: tuple = None) -> Optional[List[Dict]]:
        """Execute SELECT query and return results"""
        return self.execute_query_safe(query, params)
    
    def execute_procedure_safe(self, procedure_name: str, params: tuple = None) -> Optional[List[Dict]]:
        """Execute stored procedure with connection retry logic"""
        for attempt in range(self.max_retries):
            try:
                if not self.ensure_connection():
                    continue
                
                self.cursor.callproc(procedure_name, params or ())
                results = []
                for result in self.cursor.stored_results():
                    results.extend(result.fetchall())
                return results
                
            except Error as e:
                logger.error(f"Procedure attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(1)
                    self.reconnect()
                else:
                    st.error(f"Procedure execution failed: {e}")
                    return None
        return None
    
    def execute_procedure(self, procedure_name: str, params: tuple = None) -> Optional[List[Dict]]:
        """Execute stored procedure and return results"""
        return self.execute_procedure_safe(procedure_name, params)
    
    def execute_function(self, function_call: str) -> Any:
        """Execute MySQL function and return result"""
        try:
            if not self.ensure_connection():
                return None
                
            query = f"SELECT {function_call} as result"
            result = self.execute_query_safe(query)
            return result[0]['result'] if result and len(result) > 0 else None
        except Exception as e:
            logger.error(f"Function execution failed: {e}")
            return None
    
    def insert_data(self, query: str, params: tuple) -> bool:
        """Insert data into database"""
        try:
            if not self.ensure_connection():
                return False
                
            self.cursor.execute(query, params)
            self.connection.commit()
            return True
        except Error as e:
            logger.error(f"Insert failed: {e}")
            st.error(f"Insert failed: {e}")
            return False
    
    def update_data(self, query: str, params: tuple) -> bool:
        """Update data in database"""
        try:
            if not self.ensure_connection():
                return False
                
            self.cursor.execute(query, params)
            self.connection.commit()
            return self.cursor.rowcount > 0
        except Error as e:
            logger.error(f"Update failed: {e}")
            st.error(f"Update failed: {e}")
            return False
    
    # Specific methods for tourism system
    def get_all_destinations(self) -> Optional[List[Dict]]:
        """Get all tourist destinations"""
        query = """
        SELECT 
            td.Dest_Id,
            td.DName,
            td.DLocation,
            COALESCE(td.Avg_Rating, 0) as Avg_Rating,
            td.Category,
            td.Best_Season,
            td.Activity_Level,
            GROUP_CONCAT(DISTINCT dt.Type SEPARATOR ', ') AS Types
        FROM tourist_destination td
        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
        GROUP BY td.Dest_Id, td.DName, td.DLocation, td.Avg_Rating, 
                 td.Category, td.Best_Season, td.Activity_Level
        ORDER BY COALESCE(td.Avg_Rating, 0) DESC
        """
        return self.execute_query(query)
    
    def get_destination_details(self, dest_id: int) -> Optional[List[Dict]]:
        """Get detailed information about a destination"""
        return self.execute_procedure('get_destination_details', (dest_id,))
    
    def get_user_recommendations(self, user_id: int) -> Optional[List[Dict]]:
        """Get recommendations for a specific user"""
        return self.execute_procedure('generate_recommendations_for_user', (user_id,))
    
    def get_all_users(self) -> Optional[List[Dict]]:
        """Get all users"""
        query = "SELECT * FROM user ORDER BY User_Name"
        return self.execute_query(query)
    
    def get_reviews_for_destination(self, dest_id: int) -> Optional[List[Dict]]:
        """Get all approved reviews for a destination"""
        query = """
        SELECT 
            r.review_id,
            r.review,
            r.Rating,
            DATE(r.review_date) as review_date,
            TIME(r.review_time) as review_time,
            COALESCE(u.User_Name, 'Anonymous') as User_Name,
            COALESCE(sr.source, 'Unknown') as source
        FROM review r
        LEFT JOIN user u ON r.RUser_id = u.User_id
        LEFT JOIN source_review sr ON r.review_id = sr.SReview_id
        WHERE r.Dest_Id = %s AND r.Review_Status = 'Approved'
        ORDER BY r.review_date DESC, r.review_time DESC
        LIMIT 50
        """
        return self.execute_query(query, (dest_id,))
    
    def add_review(self, user_id: int, dest_id: int, review_text: str, rating: int, source: str = 'In-Person') -> bool:
        """Add a new review"""
        try:
            if not self.ensure_connection():
                return False
            
            # Insert review
            review_query = """
            INSERT INTO review (RUser_id, Dest_Id, review, Rating, Review_status)
            VALUES (%s, %s, %s, %s, 'Pending')
            """
            self.cursor.execute(review_query, (user_id, dest_id, review_text, rating))
            review_id = self.cursor.lastrowid
            
            # Insert source review
            source_query = "INSERT INTO source_review (SReview_id, source) VALUES (%s, %s)"
            self.cursor.execute(source_query, (review_id, source))
            
            self.connection.commit()
            return True
            
        except Error as e:
            logger.error(f"Failed to add review: {e}")
            st.error(f"Failed to add review: {e}")
            if self.connection:
                self.connection.rollback()
            return False
    
    def add_user(self, name: str, age: int, location: str, preference: str, travel_style: str, budget_type: str) -> bool:
        """Add a new user"""
        query = """
        INSERT INTO user (User_Name, Age, Location, Preference, Travel_style, Budget_Type)
        VALUES (%s, %s, %s, %s, %s, %s)
        """
        return self.insert_data(query, (name, age, location, preference, travel_style, budget_type))
    
    def get_top_destinations_by_category(self, category: str, limit: int = 5) -> Optional[List[Dict]]:
        """Get top destinations by category"""
        return self.execute_procedure('get_top_destinations_by_category', (category, limit))
    
    def get_rating_category(self, rating: float) -> str:
        """Get rating category using the database function"""
        result = self.execute_function(f'get_rating_category({rating})')
        return result if result else "Unknown"
    
    def get_destination_popularity(self, dest_id: int) -> int:
        """Get destination popularity score"""
        result = self.execute_function(f'get_destination_popularity({dest_id})')
        return result if result else 0
    
    def get_sentiment_score(self, dest_id: int) -> float:
        """Get sentiment score for destination"""
        result = self.execute_function(f'calculate_sentiment_score({dest_id})')
        return result if result else 0.0

# Initialize global database connector with caching
@st.cache_resource
def init_database():
    """Initialize database connection with caching"""
    try:
        db = TourismDatabaseConnector()
        return db
    except Exception as e:
        st.error(f"Failed to initialize database: {e}")
        return None