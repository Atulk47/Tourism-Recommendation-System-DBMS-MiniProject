from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session, Response, abort
import mysql.connector
from PIL import Image
import io
import os
from mysql.connector import Error
import bcrypt
import json
from datetime import datetime, timedelta
import secrets
import traceback
from functools import wraps
from mysql.connector import pooling

app = Flask(__name__)
app.secret_key = 'your-super-secret-key-change-this-in-production'

# Database configuration
DB_CONFIG = {
    'host': 'localhost',
    'database': 'tourismdb',
    'user': 'root',
    'password': 'infinitystone@5',
    'port': 3306,
    'autocommit': True,
    'connection_timeout': 120,
    'pool_name': 'mypool',
    'pool_size': 10,
    'pool_reset_session': True,
    'charset': 'utf8mb4',
    'use_unicode': True,
}

class DatabaseManager:
    def __init__(self):
        try:
            self.pool = mysql.connector.pooling.MySQLConnectionPool(**DB_CONFIG)
            print("Database connection pool created successfully")
        except Error as e:
            print(f"Failed to create connection pool: {e}")
            self.pool = None
    
    def get_connection(self):
        """Get connection from pool with retry logic"""
        if not self.pool:
            self.__init__()  # Try to recreate pool
        
        max_retries = 3
        for attempt in range(max_retries):
            try:
                connection = self.pool.get_connection()
                if connection.is_connected():
                    return connection
            except Exception as e:
                print(f"Connection attempt {attempt + 1} failed: {e}")
                if attempt == max_retries - 1:
                    raise
        return None
    
    def execute_query(self, query, params=None):
        """Execute query with proper connection handling"""
        connection = None
        cursor = None
        try:
            connection = self.get_connection()
            cursor = connection.cursor(dictionary=True)
            
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            
            if query.strip().upper().startswith('SELECT'):
                result = cursor.fetchall()
                return result
            else:
                connection.commit()
                return cursor.rowcount
                
        except mysql.connector.Error as err:
            print(f"Database error: {err}")
            if connection:
                connection.rollback()
            raise
        except Exception as e:
            print(f"Unexpected error: {e}")
            if connection:
                connection.rollback()
            raise
        finally:
            if cursor:
                cursor.close()
            if connection:
                connection.close()
    
    def execute_procedure(self, procedure_name, params=None):
        """Execute stored procedure with proper connection handling"""
        connection = None
        cursor = None
        try:
            connection = self.get_connection()
            cursor = connection.cursor(dictionary=True)
            
            cursor.callproc(procedure_name, params or ())
            results = []
            for result in cursor.stored_results():
                results.extend(result.fetchall())
            return results
            
        except mysql.connector.Error as err:
            print(f"Procedure error: {err}")
            raise
        except Exception as e:
            print(f"Unexpected procedure error: {e}")
            raise
        finally:
            if cursor:
                cursor.close()
            if connection:
                connection.close()

# Global database manager
db = DatabaseManager()

# Authentication decorators
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('Admin access required.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# Authentication routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        print(f"Login attempt - Username: {username}")  # Debug
        
        # Get user from database
        user_query = "SELECT * FROM auth_users WHERE username = %s AND is_active = TRUE"
        users = db.execute_query(user_query, (username,))
        
        print(f"Found users: {len(users) if users else 0}")  # Debug
        
        if users:
            user = users[0]
            print(f"User role: {user['role']}")  # Debug
            print(f"Password hash: {user['password_hash'][:20]}...")  # Debug (first 20 chars)
            
            password_valid = False
            
            # Try bcrypt first (for hashed passwords)
            try:
                if user['password_hash'].startswith('$2b$'):  # bcrypt hash
                    import bcrypt
                    password_valid = bcrypt.checkpw(password.encode('utf-8'), user['password_hash'].encode('utf-8'))
                    print("Used bcrypt verification")
                else:
                    # Plain text password (for simple admin)
                    password_valid = (password == user['password_hash'])
                    print("Used plain text verification")
            except Exception as e:
                print(f"Password check error: {e}")
                # Fallback to plain text
                password_valid = (password == user['password_hash'])
                print("Used fallback plain text verification")
            
            print(f"Password valid: {password_valid}")  # Debug
            
            if password_valid:
                # Set session
                session['user_id'] = user['auth_user_id']
                session['username'] = user['username']
                session['role'] = user['role']
                session['linked_user_id'] = user['linked_user_id']
                
                # Update last login
                try:
                    update_query = "UPDATE auth_users SET last_login = NOW() WHERE auth_user_id = %s"
                    db.execute_query(update_query, (user['auth_user_id'],))
                except Exception as e:
                    print(f"Error updating last login: {e}")
                
                flash(f'Welcome back, {username}!', 'success')
                
                # Redirect based on role
                if user['role'] == 'admin':
                    print("Redirecting to admin dashboard")
                    return redirect(url_for('admin_dashboard'))
                else:
                    print("Redirecting to user dashboard")
                    return redirect(url_for('user_dashboard'))
            else:
                flash('Invalid username or password.', 'danger')
                print("Password validation failed")
        else:
            flash('Invalid username or password.', 'danger')
            print("No user found with that username")
    
    return render_template('auth/login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        
        # Basic validation
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('auth/signup.html')
        
        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'danger')
            return render_template('auth/signup.html')
        
        # Check if username or email already exists
        check_query = "SELECT * FROM auth_users WHERE username = %s OR email = %s"
        existing = db.execute_query(check_query, (username, email))
        
        if existing:
            flash('Username or email already exists.', 'danger')
            return render_template('auth/signup.html')
        
        try:
            # Hash password
            password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            
            # Create auth user
            auth_query = """
            INSERT INTO auth_users (username, email, password_hash, role)
            VALUES (%s, %s, %s, 'user')
            """
            db.execute_query(auth_query, (username, email, password_hash))
            
            # Get the created auth user ID
            user_query = "SELECT auth_user_id FROM auth_users WHERE username = %s"
            new_auth_user = db.execute_query(user_query, (username,))
            
            if new_auth_user:
                auth_user_id = new_auth_user[0]['auth_user_id']
                
                # Create corresponding user profile
                profile_query = """
                INSERT INTO user (User_Name, Age, Location, Preference, Travel_style, Budget_Type, email)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                db.execute_query(profile_query, (
                    username, 25, '', 'Historical', 'Solo', 'Mid-Range', email
                ))
                
                # Get the created user profile ID
                profile_query = "SELECT User_id FROM user WHERE email = %s"
                new_profile = db.execute_query(profile_query, (email,))
                
                if new_profile:
                    profile_id = new_profile[0]['User_id']
                    
                    # Link auth user to profile
                    link_query = "UPDATE auth_users SET linked_user_id = %s WHERE auth_user_id = %s"
                    db.execute_query(link_query, (profile_id, auth_user_id))
            
            flash('Account created successfully! Please log in.', 'success')
            return redirect(url_for('login'))
            
        except Exception as e:
            flash(f'Error creating account: {str(e)}', 'danger')
            return render_template('auth/signup.html')
    
    return render_template('auth/signup.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('login'))

# Dashboard routes
@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if session.get('role') == 'admin':
        return redirect(url_for('admin_dashboard'))
    else:
        return redirect(url_for('user_dashboard'))







@app.context_processor
def inject_pending_counts():
    """Inject pending counts for admin navigation"""
    if session.get('role') == 'admin':
        try:
            # Get pending destinations count
            pending_dest_query = "SELECT COUNT(*) as count FROM tourist_destination WHERE user_submitted = TRUE AND admin_approved = FALSE"
            result = db.execute_query(pending_dest_query)
            pending_count = result[0]['count'] if result else 0
            
            return {'pending_count': pending_count}
        except:
            return {'pending_count': 0}
    return {}


@app.route('/track_interaction', methods=['POST'])
@login_required
def track_interaction():
    """Track user interactions for recommendation engine"""
    try:
        user_id = session.get('linked_user_id')
        data = request.get_json()
        
        interaction_type = data.get('type')  # 'view', 'click', 'like', 'dislike'
        destination_id = data.get('destination_id')
        duration = data.get('duration', 0)
        
        if not all([user_id, interaction_type, destination_id]):
            return jsonify({'error': 'Missing required data'}), 400
        
        # Insert interaction
        insert_query = """
        INSERT INTO user_interactions 
        (user_id, destination_id, interaction_type, duration_seconds, session_id)
        VALUES (%s, %s, %s, %s, %s)
        """
        session_id = session.get('user_id', 'unknown')
        db.execute_query(insert_query, (user_id, destination_id, interaction_type, duration, session_id))
        
        return jsonify({'status': 'success'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500




@app.route('/admin/upload_destination_image/<int:dest_id>', methods=['POST'])
@admin_required
def admin_upload_destination_image(dest_id):
    """Admin-only route to upload images for destinations"""
    try:
        print(f"=== ADMIN UPLOAD DEBUG ===")
        print(f"Destination ID: {dest_id}")
        print(f"Admin user: {session.get('username')}")
        print(f"Files received: {list(request.files.keys())}")
        
        # Check if destination exists
        dest_query = "SELECT DName, DLocation FROM tourist_destination WHERE Dest_Id = %s"
        destination = db.execute_query(dest_query, (dest_id,))
        
        if not destination:
            return jsonify({'error': 'Destination not found'}), 404
        
        dest_name = destination[0]['DName']
        print(f"Uploading for destination: {dest_name}")
        
        # Check if file was uploaded
        if 'destination_image' not in request.files:
            return jsonify({'error': 'No image file provided'}), 400
        
        file = request.files['destination_image']
        print(f"File details: {file.filename}, size: {file.content_length if hasattr(file, 'content_length') else 'unknown'}")
        
        if file.filename == '' or not file:
            return jsonify({'error': 'No file selected'}), 400
        
        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Please use JPG, PNG, GIF, or WebP.'}), 400
        
        # Process and compress the image
        try:
            image_data = process_and_compress_image(file)
            print(f"Image processed: {len(image_data)} bytes")
            
            # Update the destination with the new image
            update_query = "UPDATE tourist_destination SET Destination_pic = %s WHERE Dest_Id = %s"
            db.execute_query(update_query, (image_data, dest_id))
            print(f"Image updated in database for destination {dest_id}")
            
            return jsonify({
                'success': True, 
                'message': f'Image uploaded successfully for {dest_name}!',
                'image_size': f'{len(image_data) / 1024:.1f} KB'
            })
            
        except Exception as e:
            print(f"Error processing image: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': f'Error processing image: {str(e)}'}), 500
            
    except Exception as e:
        print(f"Critical error uploading admin image: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500

@app.route('/admin/remove_destination_image/<int:dest_id>', methods=['POST'])
@admin_required
def admin_remove_destination_image(dest_id):
    """Admin-only route to remove destination images"""
    try:
        print(f"=== ADMIN REMOVE DEBUG ===")
        print(f"Removing image for destination: {dest_id}")
        print(f"Admin user: {session.get('username')}")
        
        # Check if destination exists
        dest_query = "SELECT DName FROM tourist_destination WHERE Dest_Id = %s"
        destination = db.execute_query(dest_query, (dest_id,))
        
        if not destination:
            return jsonify({'error': 'Destination not found'}), 404
        
        dest_name = destination[0]['DName']
        
        # Remove the image by setting it to NULL
        update_query = "UPDATE tourist_destination SET Destination_pic = NULL WHERE Dest_Id = %s"
        db.execute_query(update_query, (dest_id,))
        print(f"Image removed from database for destination {dest_id}")
        
        return jsonify({
            'success': True, 
            'message': f'Image removed successfully from {dest_name}!'
        })
        
    except Exception as e:
        print(f"Error removing admin image: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Remove failed: {str(e)}'}), 500


@app.route('/admin/reject_destination/<int:dest_id>')
@admin_required
def reject_destination(dest_id):
    """Reject user-submitted destination (this will also delete associated reviews due to FK)"""
    try:
        delete_query = "DELETE FROM tourist_destination WHERE Dest_Id = %s"
        db.execute_query(delete_query, (dest_id,))
        flash('Destination rejected and removed.', 'info')
    except Exception as e:
        flash(f'Error rejecting destination: {str(e)}', 'danger')
    
    return redirect(url_for('pending_destinations'))



@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    """Admin dashboard with analytics"""
    try:
        # Get comprehensive statistics
        stats = {}
        
        # Basic counts with error handling
        try:
            stats['total_destinations'] = db.execute_query("SELECT COUNT(*) as count FROM tourist_destination")[0]['count']
        except:
            stats['total_destinations'] = 0
            
        try:
            stats['total_users'] = db.execute_query("SELECT COUNT(*) as count FROM user")[0]['count']
        except:
            stats['total_users'] = 0
            
        try:
            stats['total_reviews'] = db.execute_query("SELECT COUNT(*) as count FROM review")[0]['count']
        except:
            stats['total_reviews'] = 0
            
        try:
            stats['pending_reviews'] = db.execute_query("SELECT COUNT(*) as count FROM review WHERE Review_Status = 'Pending'")[0]['count']
        except:
            stats['pending_reviews'] = 0
        
        # Average ratings
        try:
            avg_rating_result = db.execute_query("SELECT AVG(Avg_Rating) as avg FROM tourist_destination WHERE Avg_Rating > 0")
            stats['avg_rating'] = float(avg_rating_result[0]['avg']) if avg_rating_result and avg_rating_result[0]['avg'] else 0.0
        except:
            stats['avg_rating'] = 0.0
        
        # Recent activities
        try:
            recent_users = db.execute_query("SELECT User_Name, Age, Location, profile_created FROM user ORDER BY profile_created DESC LIMIT 5") or []
        except:
            recent_users = []
            
        try:
            recent_reviews = db.execute_query("""
                SELECT r.review, r.Rating, r.review_date, u.User_Name, td.DName
                FROM review r
                LEFT JOIN user u ON r.RUser_id = u.User_id
                LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
                ORDER BY r.review_date DESC, r.review_time DESC
                LIMIT 5
            """) or []
        except:
            recent_reviews = []
        
        # Category distribution - ensure clean data
        try:
            category_stats_raw = db.execute_query("""
                SELECT Category, COUNT(*) as count, AVG(COALESCE(Avg_Rating, 0)) as avg_rating
                FROM tourist_destination 
                GROUP BY Category
            """) or []
            
            category_stats = []
            for stat in category_stats_raw:
                category_stats.append({
                    'Category': str(stat['Category']),
                    'count': int(stat['count']),
                    'avg_rating': float(stat['avg_rating']) if stat['avg_rating'] else 0.0
                })
        except Exception as e:
            print(f"Category stats error: {e}")
            category_stats = []
        
        # User preferences - ensure clean data
        try:
            preference_stats_raw = db.execute_query("""
                SELECT Preference, COUNT(*) as count
                FROM user 
                WHERE Preference IS NOT NULL AND Preference != ''
                GROUP BY Preference
            """) or []
            
            preference_stats = []
            for stat in preference_stats_raw:
                preference_stats.append({
                    'Preference': str(stat['Preference']),
                    'count': int(stat['count'])
                })
        except Exception as e:
            print(f"Preference stats error: {e}")
            preference_stats = []
        
        # Top destinations
        try:
            top_destinations = db.execute_query("""
                SELECT DName, DLocation, COALESCE(Avg_Rating, 0) as Avg_Rating, Category
                FROM tourist_destination 
                ORDER BY COALESCE(Avg_Rating, 0) DESC 
                LIMIT 5
            """) or []
        except:
            top_destinations = []
        
        return render_template('admin/dashboard.html', 
                             stats=stats,
                             recent_users=recent_users,
                             recent_reviews=recent_reviews,
                             category_stats=category_stats,
                             preference_stats=preference_stats,
                             top_destinations=top_destinations)
                             
    except Exception as e:
        print(f"Admin dashboard error: {e}")
        flash(f'Error loading admin dashboard: {str(e)}', 'danger')
        return render_template('admin/dashboard.html', 
                             stats={
                                 'total_destinations': 0,
                                 'total_users': 0,
                                 'total_reviews': 0,
                                 'pending_reviews': 0,
                                 'avg_rating': 0.0
                             }, 
                             recent_users=[], 
                             recent_reviews=[],
                             category_stats=[], 
                             preference_stats=[], 
                             top_destinations=[])
@app.route('/dashboard')
@login_required  
def dashboard():
    """Redirect to appropriate dashboard based on role"""
    if session.get('role') == 'admin':
        return redirect(url_for('admin_dashboard'))
    elif session.get('role') == 'user':
        return redirect(url_for('user_dashboard'))
    else:
        # Fallback for users without proper role
        return redirect(url_for('login'))
    




@app.route('/user/dashboard')
@login_required
def user_dashboard():
    """Fixed user dashboard with proper data fetching"""
    try:
        user_id = session.get('linked_user_id')
        username = session.get('username', 'User')
        
        print(f"=== DASHBOARD DEBUG ===")
        print(f"Session user_id: {session.get('user_id')}")
        print(f"Session username: {username}")
        print(f"Session linked_user_id: {user_id}")
        print(f"Session role: {session.get('role')}")
        
        # Default user object with session username
        user = {
            'User_Name': username,
            'Age': 25,
            'Location': 'Not Set',
            'Travel_style': 'Solo',
            'Budget_Type': 'Mid-Range',
            'Preference': 'Historical',
            'bio': '',
            'email': session.get('email', '')
        }
        
        # Try to get real user data if linked_user_id exists
        if user_id:
            try:
                user_query = "SELECT * FROM user WHERE User_id = %s LIMIT 1"
                user_result = db.execute_query(user_query, (user_id,))
                print(f"User query result: {user_result}")
                
                if user_result and len(user_result) > 0:
                    fetched_user = user_result[0]
                    print(f"Fetched user data: {fetched_user}")
                    
                    # Update user object with database data
                    user.update({
                        'User_Name': fetched_user.get('User_Name', username),
                        'Age': fetched_user.get('Age', 25),
                        'Location': fetched_user.get('Location', 'Not Set'),
                        'Travel_style': fetched_user.get('Travel_style', 'Solo'),
                        'Budget_Type': fetched_user.get('Budget_Type', 'Mid-Range'),
                        'Preference': fetched_user.get('Preference', 'Historical'),
                        'bio': fetched_user.get('bio', ''),
                        'email': fetched_user.get('email', '')
                    })
                    print(f"Updated user object: {user}")
                else:
                    print("No user profile found - using defaults")
            except Exception as e:
                print(f"Error getting user profile: {e}")
        else:
            print("No linked_user_id found - using session username")
        
        # Get recommendations safely - FIXED QUERY
        recommendations = []
        if user_id:
            try:
                print("Fetching recommendations...")
                # CORRECTED QUERY with Dest_Id included
                rec_query = """
                SELECT r.*, 
                       td.Dest_Id,
                       td.DName, 
                       td.DLocation, 
                       td.Avg_Rating, 
                       td.Category, 
                       td.Best_Season,
                       td.Activity_Level,
                       GROUP_CONCAT(dt.Type SEPARATOR ', ') as Types
                FROM recommendation r
                JOIN tourist_destination td ON r.REDestination_id = td.Dest_Id
                LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
                WHERE r.REUser_id = %s AND r.Status = 'Active'
                GROUP BY r.recommendation_id
                ORDER BY r.recommendation_id
                LIMIT 6   
                """
                recommendations = db.execute_query(rec_query, (user_id,)) or []
                print(f"Found {len(recommendations)} existing recommendations")
                
                # Debug: Print first recommendation to check structure
                if recommendations:
                    print(f"First recommendation keys: {list(recommendations[0].keys())}")
                    print(f"First recommendation Dest_Id: {recommendations[0].get('Dest_Id')}")
                
                # If no recommendations exist, try to generate them
                if not recommendations:
                    print("No recommendations found. Generating new ones...")
                    try:
                        db.execute_procedure('generate_recommendations_for_user', (user_id,))
                        print("Successfully called stored procedure")
                        
                        # Re-fetch after generation
                        recommendations = db.execute_query(rec_query, (user_id,)) or []
                        print(f"After generation: {len(recommendations)} recommendations")
                    except Exception as proc_error:
                        print(f"Error calling stored procedure: {proc_error}")
                        
                        # Fallback: create some basic recommendations manually
                        fallback_query = """
                        SELECT td.Dest_Id, td.DName, td.DLocation, td.Avg_Rating, td.Category, td.Best_Season, td.Activity_Level,
                               GROUP_CONCAT(dt.Type SEPARATOR ', ') as Types
                        FROM tourist_destination td
                        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
                        WHERE td.admin_approved = TRUE 
                        GROUP BY td.Dest_Id
                        ORDER BY td.Avg_Rating DESC 
                        LIMIT 6
                        """
                        fallback_destinations = db.execute_query(fallback_query) or []
                        
                        # Insert fallback recommendations
                        for dest in fallback_destinations:
                            try:
                                fallback_insert = """
                                INSERT INTO recommendation (reason, generated_data, Status, REUser_id, REDestination_id)
                                VALUES (%s, %s, 'Active', %s, %s)
                                """
                                reason = f"Popular destination: {dest['DName']}"
                                generated_data = "Match_Score: 75"
                                db.execute_query(fallback_insert, (reason, generated_data, user_id, dest['Dest_Id']))
                            except Exception as insert_error:
                                print(f"Error inserting fallback recommendation: {insert_error}")
                        
                        # Re-fetch after fallback insertion
                        recommendations = db.execute_query(rec_query, (user_id,)) or []
                        print(f"After fallback: {len(recommendations)} recommendations")
                
            except Exception as e:
                print(f"Error getting recommendations: {e}")
                recommendations = []
        
        # Get user reviews safely
        user_reviews = []
        if user_id:
            try:
                reviews_query = """
                SELECT r.review_id, r.review, r.Rating, r.review_date, r.Review_Status,
                       COALESCE(td.DName, 'Unknown') as DName, 
                       COALESCE(td.DLocation, 'Unknown') as DLocation
                FROM review r
                LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
                WHERE r.RUser_id = %s
                ORDER BY r.review_date DESC
                LIMIT 10
                """
                user_reviews = db.execute_query(reviews_query, (user_id,)) or []
                print(f"Found {len(user_reviews)} user reviews")
            except Exception as e:
                print(f"Error getting user reviews: {e}")
                user_reviews = []
        
        # Get popular destinations safely
        popular_destinations = []
        try:
            popular_query = """
            SELECT Dest_Id, DName, DLocation, Avg_Rating, Category
            FROM tourist_destination 
            WHERE COALESCE(admin_approved, TRUE) = TRUE 
            AND COALESCE(Avg_Rating, 0) >= 3.0
            ORDER BY COALESCE(Avg_Rating, 0) DESC
            LIMIT 6
            """
            popular_destinations = db.execute_query(popular_query) or []
            print(f"Found {len(popular_destinations)} popular destinations")
        except Exception as e:
            print(f"Error getting popular destinations: {e}")
            popular_destinations = []
            
        print(f"=== FINAL DATA ===")
        print(f"User: {user}")
        print(f"Recommendations: {len(recommendations)}")
        print(f"Reviews: {len(user_reviews)}")
        print(f"Popular: {len(popular_destinations)}")
        print("=== END DEBUG ===")
        
        return render_template('user/dashboard.html',
                             user=user,
                             recommendations=recommendations,
                             user_reviews=user_reviews,
                             popular_destinations=popular_destinations)
                             
    except Exception as e:
        print(f"Critical dashboard error: {e}")
        import traceback
        traceback.print_exc()
        
        # Emergency fallback
        return render_template('user/dashboard.html',
                             user={'User_Name': session.get('username', 'Guest'), 'Age': 25, 'Location': 'Unknown', 
                                   'Travel_style': 'Solo', 'Budget_Type': 'Mid-Range', 'Preference': 'Historical'},
                             recommendations=[],
                             user_reviews=[],
                             popular_destinations=[])

def calculate_smart_match_percentage(user, recommendation):
    """Calculate smart match percentage based on multiple factors"""
    score = 0
    max_score = 100
    
    # Preference match (40 points)
    if recommendation.get('Types'):
        dest_types = [t.strip() for t in recommendation['Types'].split(',')]
        if user['Preference'] in dest_types:
            score += 40
        else:
            score += 10  # Partial credit for having any type
    
    # Budget match (25 points)
    if user['Budget_Type'] == recommendation['Category']:
        score += 25
    elif abs(['Budget', 'Mid-Range', 'Luxury', 'Premium'].index(user['Budget_Type']) - 
            ['Budget', 'Mid-Range', 'Luxury', 'Premium'].index(recommendation['Category'])) == 1:
        score += 15  # Adjacent budget categories
    else:
        score += 5   # Different budget but still some compatibility
    
    # Rating quality (20 points)
    rating = recommendation.get('Avg_Rating', 0)
    if rating >= 4.5:
        score += 20
    elif rating >= 4.0:
        score += 15
    elif rating >= 3.5:
        score += 10
    else:
        score += 5
    
    # Season compatibility (10 points)
    if recommendation.get('Best_Season') in ['Year-Round']:
        score += 10
    else:
        score += 7
    
    # Novelty bonus (5 points) - new destinations get slight boost
    score += 5
    
    return min(score, max_score)



@app.route('/my_reviews')
@login_required
def my_reviews():
    """Show only the current user's reviews"""
    try:
        user_id = session.get('linked_user_id')
        username = session.get('username', 'User')
        
        if not user_id:
            flash('User profile not found. Please log in again.', 'danger')
            return redirect(url_for('login'))
        
        # Get all reviews by the current user (no limit)
        user_reviews_query = """
        SELECT r.review_id, r.RUser_id, r.Dest_Id, r.review, r.Rating, 
               r.Review_Status, r.review_date, r.review_time,
               COALESCE(td.DName, 'Unknown Destination') as DName, 
               COALESCE(td.DLocation, 'Unknown Location') as DLocation,
               td.Category, td.Avg_Rating,
               sr.source,
               GROUP_CONCAT(dt.Type SEPARATOR ', ') as Types
        FROM review r
        LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
        LEFT JOIN source_review sr ON r.review_id = sr.SReview_id
        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
        WHERE r.RUser_id = %s
        GROUP BY r.review_id
        ORDER BY r.review_date DESC, r.review_time DESC
        """
        
        user_reviews = db.execute_query(user_reviews_query, (user_id,)) or []
        
        # Get user stats for the header
        stats_query = """
        SELECT 
            COUNT(*) as total_reviews,
            AVG(Rating) as avg_rating_given,
            COUNT(CASE WHEN Review_Status = 'Approved' THEN 1 END) as approved_count,
            COUNT(CASE WHEN Review_Status = 'Pending' THEN 1 END) as pending_count,
            COUNT(CASE WHEN Review_Status = 'Rejected' THEN 1 END) as rejected_count
        FROM review 
        WHERE RUser_id = %s
        """
        
        stats_result = db.execute_query(stats_query, (user_id,))
        user_stats = stats_result[0] if stats_result else {
            'total_reviews': 0,
            'avg_rating_given': 0,
            'approved_count': 0,
            'pending_count': 0,
            'rejected_count': 0
        }
        
        print(f"=== MY REVIEWS DEBUG ===")
        print(f"User ID: {user_id}")
        print(f"Username: {username}")
        print(f"Total reviews found: {len(user_reviews)}")
        print(f"User stats: {user_stats}")
        print("=== END DEBUG ===")
        
        return render_template('user/my_reviews.html', 
                             user_reviews=user_reviews,
                             user_stats=user_stats,
                             username=username)
        
    except Exception as e:
        print(f"Error loading my reviews: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Error loading your reviews: {str(e)}', 'error')
        return redirect(url_for('user_dashboard'))
    

    
@app.route('/refresh_my_recommendations')
@login_required
def refresh_my_recommendations():
    """Manually refresh user's recommendations"""
    try:
        user_id = session.get('linked_user_id')
        if not user_id:
            return jsonify({'error': 'User not found'}), 404
        
        # Regenerate recommendations
        db.execute_procedure('generate_recommendations_for_user', (user_id,))
        
        return jsonify({
            'success': True,
            'message': 'Recommendations refreshed based on your current preferences!'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/destination_image/<int:dest_id>')
def serve_destination_image(dest_id):
    """Serve destination image from database or return placeholder"""
    try:
        query = "SELECT Destination_pic FROM tourist_destination WHERE Dest_Id = %s"
        result = db.execute_query(query, (dest_id,))
        
        if not result or not result[0]['Destination_pic']:
            # Return 404 instead of redirect for better error handling
            from flask import abort
            abort(404)
        
        return Response(
            result[0]['Destination_pic'],
            mimetype='image/jpeg',
            headers={
                'Cache-Control': 'public, max-age=86400',
                'Content-Disposition': f'inline; filename="destination_{dest_id}.jpg"'
            }
        )
        
    except Exception as e:
        print(f"Error serving image for destination {dest_id}: {e}")
        from flask import abort
        abort(404)

@app.route('/destination_thumbnail/<int:dest_id>')
def serve_destination_thumbnail(dest_id):
    """Serve thumbnail or return 404"""
    try:
        query = "SELECT Destination_pic FROM tourist_destination WHERE Dest_Id = %s"
        result = db.execute_query(query, (dest_id,))
        
        if not result or not result[0]['Destination_pic']:
            from flask import abort
            abort(404)
        
        # Create thumbnail on-the-fly
        img_data = result[0]['Destination_pic']
        img = Image.open(io.BytesIO(img_data))
        
        # Create thumbnail (60x60 to match template)
        img.thumbnail((60, 60), Image.Resampling.LANCZOS)
        
        output = io.BytesIO()
        img.save(output, format='JPEG', quality=80)
        
        return Response(
            output.getvalue(),
            mimetype='image/jpeg',
            headers={'Cache-Control': 'public, max-age=86400'}
        )
        
    except Exception as e:
        print(f"Error serving thumbnail for destination {dest_id}: {e}")
        from flask import abort
        abort(404)

@app.route('/check_destination_image/<int:dest_id>')
def check_destination_image(dest_id):
    """Check if destination has an image"""
    try:
        query = "SELECT Destination_pic IS NOT NULL as has_image FROM tourist_destination WHERE Dest_Id = %s"
        result = db.execute_query(query, (dest_id,))
        
        has_image = result[0]['has_image'] if result else False
        return {'has_image': bool(has_image)}, 200
        
    except Exception as e:
        return {'has_image': False, 'error': str(e)}, 500
# Destination routes (existing ones updated with authentication)
@app.route('/destinations')
@login_required
def destinations():
    """Destinations page with MySQL functions"""
    try:
     
        query = """
        SELECT td.*, 
               GROUP_CONCAT(DISTINCT dt.Type SEPARATOR ', ') AS Types,
               get_rating_category(td.Avg_Rating) AS rating_category,
               count_approved_reviews(td.Dest_Id) AS approved_review_count,
               get_destination_popularity(td.Dest_Id) AS popularity_score
        FROM tourist_destination td
        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
        WHERE td.admin_approved = TRUE
        GROUP BY td.Dest_Id
        ORDER BY td.Avg_Rating DESC
        """
        destinations = db.execute_query(query) or []
        
        # Debug: Print function results
        for dest in destinations[:3]:  # Print first 3 for debugging
            print(f"Destination: {dest['DName']}")
            print(f"Rating: {dest['Avg_Rating']}")
            print(f"Category (from function): {dest.get('rating_category', 'N/A')}")
            print(f"Approved reviews (from function): {dest.get('approved_review_count', 0)}")
            print(f"Popularity (from function): {dest.get('popularity_score', 0)}")
            print("---")
        
        return render_template('destinations.html', destinations=destinations)
    except Exception as e:
        print(f"Error loading destinations with functions: {e}")
        flash(f'Error loading destinations: {str(e)}', 'error')
        return render_template('destinations.html', destinations=[])
    


@app.route('/debug/user_data')
@login_required
def debug_user_data():
    """Debug route to check user data linking"""
    try:
        html = "<h1>User Data Debug</h1>"
        
        # Check session data
        html += "<h2>Session Data:</h2>"
        html += f"<p><strong>user_id:</strong> {session.get('user_id')}</p>"
        html += f"<p><strong>username:</strong> {session.get('username')}</p>"
        html += f"<p><strong>role:</strong> {session.get('role')}</p>"
        html += f"<p><strong>linked_user_id:</strong> {session.get('linked_user_id')}</p>"
        
        # Check auth_users table
        html += "<h2>Auth Users Data:</h2>"
        auth_query = "SELECT * FROM auth_users WHERE username = %s"
        auth_data = db.execute_query(auth_query, (session.get('username'),))
        if auth_data:
            auth_user = auth_data[0]
            html += f"<p><strong>auth_user_id:</strong> {auth_user['auth_user_id']}</p>"
            html += f"<p><strong>linked_user_id:</strong> {auth_user['linked_user_id']}</p>"
            html += f"<p><strong>email:</strong> {auth_user['email']}</p>"
            html += f"<p><strong>is_active:</strong> {auth_user['is_active']}</p>"
        else:
            html += "<p><strong>ERROR:</strong> No auth user found!</p>"
        
        # Check user profile table
        html += "<h2>User Profile Data:</h2>"
        user_id = session.get('linked_user_id')
        if user_id:
            user_query = "SELECT * FROM user WHERE User_id = %s"
            user_data = db.execute_query(user_query, (user_id,))
            if user_data:
                user = user_data[0]
                html += f"<p><strong>User_id:</strong> {user['User_id']}</p>"
                html += f"<p><strong>User_Name:</strong> {user['User_Name']}</p>"
                html += f"<p><strong>Age:</strong> {user['Age']}</p>"
                html += f"<p><strong>Location:</strong> {user['Location']}</p>"
                html += f"<p><strong>Preference:</strong> {user['Preference']}</p>"
                html += f"<p><strong>Travel_style:</strong> {user['Travel_style']}</p>"
                html += f"<p><strong>Budget_Type:</strong> {user['Budget_Type']}</p>"
                html += f"<p><strong>bio:</strong> {user.get('bio', 'None')}</p>"
            else:
                html += "<p><strong>ERROR:</strong> No user profile found!</p>"
        else:
            html += "<p><strong>ERROR:</strong> No linked_user_id in session!</p>"
        
        # Check recommendations
        html += "<h2>Recommendations Data:</h2>"
        if user_id:
            rec_query = "SELECT * FROM recommendation WHERE REUser_id = %s"
            rec_data = db.execute_query(rec_query, (user_id,))
            html += f"<p><strong>Recommendation count:</strong> {len(rec_data) if rec_data else 0}</p>"
            if rec_data:
                for rec in rec_data[:3]:  # Show first 3
                    html += f"<p>Rec ID: {rec['recommendation_id']} - Dest ID: {rec['REDestination_id']} - Status: {rec['Status']}</p>"
        
        html += "<br><a href='/user/dashboard'>Back to Dashboard</a>"
        return html
        
    except Exception as e:
        return f"<h1>Debug Error</h1><p>{str(e)}</p>"
    


@app.route('/debug/destination_types')
@admin_required
def debug_destination_types():
    """Debug route to check destination types"""
    try:
        query = """
        SELECT td.Dest_Id, td.DName, td.DLocation, 
               GROUP_CONCAT(dt.Type SEPARATOR ', ') as Types
        FROM tourist_destination td
        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
        GROUP BY td.Dest_Id, td.DName, td.DLocation
        ORDER BY td.Dest_Id DESC
        LIMIT 20
        """
        destinations = db.execute_query(query) or []
        
        html = "<h1>Destination Types Debug</h1>"
        html += f"<p>Recent destinations with their types:</p>"
        html += "<table border='1' style='border-collapse: collapse;'>"
        html += "<tr><th>ID</th><th>Name</th><th>Location</th><th>Types</th></tr>"
        
        for dest in destinations:
            html += f"<tr>"
            html += f"<td>{dest.get('Dest_Id')}</td>"
            html += f"<td>{dest.get('DName')}</td>"
            html += f"<td>{dest.get('DLocation')}</td>"
            html += f"<td><strong>{dest.get('Types', 'No types assigned')}</strong></td>"
            html += "</tr>"
        
        html += "</table>"
        html += "<p><a href='/reviews'>Back to Reviews</a></p>"
        return html
        
    except Exception as e:
        return f"Error: {str(e)}"


@app.route('/debug_form', methods=['POST'])
def debug_form():
    """Debug route to see what form data is being sent"""
    print("=== FORM DEBUG ===")
    print(f"Form data: {dict(request.form)}")
    print(f"Method: {request.method}")
    print(f"Content Type: {request.content_type}")
    print(f"Session: {dict(session)}")
    print("=== END DEBUG ===")
    return f"Form data received: {dict(request.form)}"

@app.route('/destination/<int:dest_id>')
@login_required
def destination_details(dest_id):
    """Destination details page using MySQL functions"""
    try:
        # USING BOTH STORED PROCEDURE AND FUNCTIONS
        details = db.execute_procedure('get_destination_details', (dest_id,))
        
        if not details:
            flash('Destination not found', 'error')
            return redirect(url_for('destinations'))
        
        destination = details[0]
        
        # ENHANCE with MySQL functions
        function_query = """
        SELECT 
            get_rating_category(td.Avg_Rating) AS rating_category,
            count_approved_reviews(td.Dest_Id) AS approved_review_count,
            get_destination_popularity(td.Dest_Id) AS popularity_score,
            calculate_sentiment_score(td.Dest_Id) AS sentiment_score
        FROM tourist_destination td
        WHERE td.Dest_Id = %s
        """
        
        function_results = db.execute_query(function_query, (dest_id,))
        if function_results:
            destination.update(function_results[0])  # Add function results to destination data
        
        # Debug: Print function results
        print(f"=== FUNCTION RESULTS DEBUG ===")
        print(f"Destination: {destination['DName']}")
        print(f"Rating: {destination['Avg_Rating']}")
        print(f"Rating Category (function): {destination.get('rating_category', 'N/A')}")
        print(f"Approved Reviews (function): {destination.get('approved_review_count', 0)}")
        print(f"Popularity Score (function): {destination.get('popularity_score', 0)}")
        print(f"Sentiment Score (function): {destination.get('sentiment_score', 0)}")
        print("=== END DEBUG ===")
        
        # Get reviews (existing code)
        reviews_query = """
        SELECT r.*, u.User_Name, sr.source
        FROM review r
        LEFT JOIN user u ON r.RUser_id = u.User_id
        LEFT JOIN source_review sr ON r.review_id = sr.SReview_id
        WHERE r.Dest_Id = %s AND r.Review_Status = 'Approved'
        ORDER BY r.review_date DESC
        """
        reviews = db.execute_query(reviews_query, (dest_id,)) or []
        
        # Check if current user has reviewed this destination (existing code)
        user_review = None
        if session.get('linked_user_id'):
            user_review_query = """
            SELECT * FROM review 
            WHERE RUser_id = %s AND Dest_Id = %s
            """
            user_reviews = db.execute_query(user_review_query, (session.get('linked_user_id'), dest_id))
            if user_reviews:
                user_review = user_reviews[0]
        
        return render_template('destination_details.html', 
                             destination=destination, 
                             reviews=reviews,
                             user_review=user_review,
                             dest_id=dest_id)
    except Exception as e:
        print(f"Error loading destination details with functions: {e}")
        flash(f'Error loading destination details: {str(e)}', 'error')
        return redirect(url_for('destinations'))

# User and Review routes
@app.route('/users')
@admin_required
def users():
    """Admin-only users page"""
    try:
        query = """
        SELECT u.*, au.username, au.email as auth_email, au.last_login, au.is_active
        FROM user u
        LEFT JOIN auth_users au ON u.User_id = au.linked_user_id
        ORDER BY u.User_Name
        """
        users = db.execute_query(query) or []
        return render_template('admin/users.html', users=users)
    except Exception as e:
        flash(f'Error loading users: {str(e)}', 'error')
        return render_template('admin/users.html', users=[])

@app.route('/profile')
@login_required
def user_profile():
    """User profile page"""
    try:
        user_id = session.get('linked_user_id')
        if not user_id:
            flash('User profile not found.', 'danger')
            return redirect(url_for('logout'))
        
        # Make sure we get only ONE user profile
        user_query = "SELECT * FROM user WHERE User_id = %s LIMIT 1"
        user_profile = db.execute_query(user_query, (user_id,))
        
        if not user_profile or len(user_profile) == 0:
            flash('User profile not found.', 'danger')
            return redirect(url_for('logout'))
        
        return render_template('user/profile.html', user=user_profile[0])
        
    except Exception as e:
        print(f"Profile error: {e}")
        flash(f'Error loading profile: {str(e)}', 'danger')
        return redirect(url_for('user_dashboard'))

@app.route('/update_profile', methods=['POST'])
@login_required
def update_profile():
    """Update user profile and refresh recommendations"""
    try:
        user_id = session.get('linked_user_id')
        if not user_id:
            flash('User profile not found.', 'danger')
            return redirect(url_for('logout'))
        
        # Get old preferences for comparison
        old_profile_query = "SELECT Preference, Budget_Type, Travel_style FROM user WHERE User_id = %s"
        old_profile = db.execute_query(old_profile_query, (user_id,))
        old_preference = old_profile[0]['Preference'] if old_profile else None
        old_budget = old_profile[0]['Budget_Type'] if old_profile else None
        old_travel_style = old_profile[0]['Travel_style'] if old_profile else None
        
        # Get new preferences
        age = request.form.get('age')
        location = request.form.get('location')
        preference = request.form.get('preference')
        travel_style = request.form.get('travel_style')
        budget_type = request.form.get('budget_type')
        bio = request.form.get('bio')
        
        # Update profile
        update_query = """
        UPDATE user 
        SET Age = %s, Location = %s, Preference = %s, Travel_style = %s, Budget_Type = %s, bio = %s
        WHERE User_id = %s
        """
        db.execute_query(update_query, (age, location, preference, travel_style, budget_type, bio, user_id))
        
        # Check if key preferences changed
        preferences_changed = (
            old_preference != preference or 
            old_budget != budget_type or 
            old_travel_style != travel_style
        )
        
        if preferences_changed:
            try:
                # Regenerate recommendations
                print(f"🔄 Preferences changed for user {user_id}. Refreshing recommendations...")
                db.execute_procedure('generate_recommendations_for_user', (user_id,))
                flash('Profile updated successfully! Your recommendations have been refreshed based on your new preferences.', 'success')
            except Exception as e:
                print(f"Error refreshing recommendations: {e}")
                flash('Profile updated successfully! (Recommendations will refresh on next login)', 'success')
        else:
            flash('Profile updated successfully!', 'success')
        
        return redirect(url_for('user_profile'))
        
    except Exception as e:
        flash(f'Error updating profile: {str(e)}', 'danger')
        return redirect(url_for('user_profile'))
    


@app.route('/reviews')
@login_required
def reviews():
    """Reviews page with admin controls"""
    try:
        # Get all destinations for dropdown
        if session.get('role') == 'admin':
            dest_query = """
            SELECT Dest_Id, DName, DLocation 
            FROM tourist_destination 
            ORDER BY DName
            """
        else:
            dest_query = """
            SELECT Dest_Id, DName, DLocation 
            FROM tourist_destination 
            WHERE admin_approved = TRUE
            ORDER BY DName
            """
        destinations = db.execute_query(dest_query) or []
        
        # Get reviews with destination info
        if session.get('role') == 'admin':
            reviews_query = """
            SELECT r.review_id, r.RUser_id, r.Dest_Id, r.review, r.Rating, 
                   r.Review_Status, r.review_date, r.review_time,
                   u.User_Name, 
                   COALESCE(td.DName, 'Unknown Destination') as DName, 
                   COALESCE(td.DLocation, 'Unknown Location') as DLocation, 
                   sr.source,
                   COALESCE(td.user_submitted, FALSE) as user_submitted, 
                   COALESCE(td.admin_approved, TRUE) as dest_approved
            FROM review r
            LEFT JOIN user u ON r.RUser_id = u.User_id
            LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
            LEFT JOIN source_review sr ON r.review_id = sr.SReview_id
            ORDER BY 
                CASE 
                    WHEN r.Review_Status = 'Pending' THEN 1 
                    WHEN r.Review_Status = 'Approved' THEN 2 
                    ELSE 3 
                END,
                r.review_date DESC, r.review_time DESC
            LIMIT 100
            """
            reviews = db.execute_query(reviews_query) or []
        else:
            reviews_query = """
            SELECT r.review_id, r.RUser_id, r.Dest_Id, r.review, r.Rating, 
                   r.Review_Status, r.review_date, r.review_time,
                   u.User_Name, 
                   td.DName, td.DLocation, sr.source
            FROM review r
            LEFT JOIN user u ON r.RUser_id = u.User_id
            LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
            LEFT JOIN source_review sr ON r.review_id = sr.SReview_id
            WHERE r.Review_Status = 'Approved' AND td.admin_approved = TRUE
            ORDER BY r.review_date DESC, r.review_time DESC
            LIMIT 50
            """
            reviews = db.execute_query(reviews_query) or []
        
        # DEBUG: Print what we're sending to template
        print(f"=== REVIEWS DEBUG ===")
        print(f"User role: {session.get('role')}")
        print(f"Destinations count: {len(destinations)}")
        print(f"Reviews count: {len(reviews)}")
        if reviews:
            print(f"First review keys: {list(reviews[0].keys())}")
            print(f"First review: {reviews[0]}")
        print("=== END DEBUG ===")
        
        return render_template('reviews.html', destinations=destinations, reviews=reviews)
        
    except Exception as e:
        print(f"Error loading reviews: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Error loading reviews: {str(e)}', 'error')
        return render_template('reviews.html', destinations=[], reviews=[])

# Add these new routes for quick approval/rejection
@app.route('/admin/quick_approve_review/<int:review_id>')
@admin_required
def quick_approve_review(review_id):
    """Quick approve a review and its destination if needed"""
    try:
        # Get review details
        review_query = """
        SELECT r.*, td.user_submitted, td.admin_approved, td.DName 
        FROM review r
        LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
        WHERE r.review_id = %s
        """
        review_data = db.execute_query(review_query, (review_id,))
        
        if not review_data:
            flash('Review not found.', 'danger')
            return redirect(url_for('reviews'))
        
        review = review_data[0]
        
        # Approve the review
        approve_review_query = "UPDATE review SET Review_Status = 'Approved' WHERE review_id = %s"
        db.execute_query(approve_review_query, (review_id,))
        
        # If destination is user-submitted and not approved, approve it too
        if review.get('user_submitted') and not review.get('admin_approved'):
            approve_dest_query = "UPDATE tourist_destination SET admin_approved = TRUE WHERE Dest_Id = %s"
            db.execute_query(approve_dest_query, (review['Dest_Id'],))
            flash(f'Review approved! Destination "{review["DName"]}" was also approved.', 'success')
        else:
            flash('Review approved successfully!', 'success')
        
    except Exception as e:
        print(f"Error approving review: {e}")
        flash(f'Error approving review: {str(e)}', 'danger')
    
    return redirect(url_for('reviews'))

@app.route('/admin/quick_reject_review/<int:review_id>')
@admin_required
def quick_reject_review(review_id):
    """Reject and DELETE a review permanently"""
    try:
        # Get review details for flash message
        review_query = """
        SELECT r.review, td.DName, u.User_Name
        FROM review r
        LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id  
        LEFT JOIN user u ON r.RUser_id = u.User_id
        WHERE r.review_id = %s
        """
        review_data = db.execute_query(review_query, (review_id,))
        
        if review_data:
            review_info = review_data[0]
            dest_name = review_info.get('DName', 'Unknown Destination')
            user_name = review_info.get('User_Name', 'Unknown User')
        else:
            dest_name = 'Unknown Destination'
            user_name = 'Unknown User'
        
        # Delete the review permanently (this also removes from source_review due to foreign key)
        delete_query = "DELETE FROM review WHERE review_id = %s"
        db.execute_query(delete_query, (review_id,))
        
        flash(f'Review by {user_name} for "{dest_name}" has been rejected and permanently deleted.', 'warning')
        
    except Exception as e:
        print(f"Error rejecting review: {e}")
        flash(f'Error rejecting review: {str(e)}', 'danger')
    
    return redirect(url_for('reviews'))

@app.route('/admin/delete_destination/<int:dest_id>')
@admin_required
def delete_destination(dest_id):
    """Delete user-submitted destination and ALL its reviews"""
    try:
        # Get destination name and review count for flash message
        dest_query = """
        SELECT td.DName, COUNT(r.review_id) as review_count
        FROM tourist_destination td
        LEFT JOIN review r ON td.Dest_Id = r.Dest_Id
        WHERE td.Dest_Id = %s
        GROUP BY td.Dest_Id, td.DName
        """
        dest_data = db.execute_query(dest_query, (dest_id,))
        
        if dest_data:
            dest_name = dest_data[0]['DName']
            review_count = dest_data[0]['review_count']
        else:
            dest_name = 'Unknown Destination'
            review_count = 0
        
        # Delete destination (cascades to reviews due to foreign key constraints)
        delete_query = "DELETE FROM tourist_destination WHERE Dest_Id = %s"
        db.execute_query(delete_query, (dest_id,))
        
        flash(f'Destination "{dest_name}" and {review_count} associated review(s) have been permanently deleted.', 'warning')
        
    except Exception as e:
        print(f"Error deleting destination: {e}")
        flash(f'Error deleting destination: {str(e)}', 'danger')
    
    return redirect(url_for('reviews'))

@app.route('/add_review', methods=['POST'])
@login_required
def add_review():
    """Add new review with improved image and destination type handling"""
    connection = None
    cursor = None
    try:
        print("=== ADD REVIEW WITH TYPES DEBUG ===")
        print(f"Form data: {dict(request.form)}")
        print(f"Form lists: {dict(request.form.lists())}")  # This will show multiple values
        
        user_id = session.get('linked_user_id')
        if not user_id:
            flash('User profile not found. Please log in again.', 'danger')
            return redirect(url_for('reviews'))
        
        # Validate form fields
        destination_type = request.form.get('destination_type')
        rating = request.form.get('rating')
        review_text = request.form.get('review', '').strip()
        source = request.form.get('source', 'In-Person')
        
        if not all([destination_type, rating, review_text]):
            flash('Please fill in all required fields.', 'danger')
            return redirect(url_for('reviews'))
        
        rating = int(rating)
        if rating < 1 or rating > 5:
            flash('Rating must be between 1 and 5.', 'danger')
            return redirect(url_for('reviews'))
        
        if len(review_text) < 10:
            flash('Review must be at least 10 characters long.', 'danger')
            return redirect(url_for('reviews'))
        
        dest_id = None
        
        # Get dedicated connection for this transaction
        connection = db.get_connection()
        cursor = connection.cursor(dictionary=True)
        
        if destination_type == 'existing':
            dest_id = int(request.form.get('dest_id'))
            print(f"Using existing destination: {dest_id}")
            
        else:  # new destination
            destination_name = request.form.get('new_destination_name', '').strip()
            destination_location = request.form.get('new_destination_location', '').strip()
            
            # Get selected destination types
            selected_types = request.form.getlist('destination_types')
            print(f"Selected destination types: {selected_types}")
            
            if not destination_name or not destination_location:
                flash('Please provide both destination name and location.', 'danger')
                return redirect(url_for('reviews'))
            
            if not selected_types:
                flash('Please select at least one destination type.', 'danger')
                return redirect(url_for('reviews'))
            
            # Validate that selected types are from the allowed enum values
            allowed_types = ['Historical', 'Beach-type', 'Adventure', 'Religious', 'Entertainment']
            invalid_types = [t for t in selected_types if t not in allowed_types]
            if invalid_types:
                flash(f'Invalid destination types: {", ".join(invalid_types)}', 'danger')
                return redirect(url_for('reviews'))
            
            print(f"Creating new destination: {destination_name} in {destination_location} with types: {selected_types}")
            
            # Process image BEFORE database operations
            destination_image = None
            if 'destination_image' in request.files:
                file = request.files['destination_image']
                
                if file and file.filename and allowed_file(file.filename):
                    try:
                        print("Processing image...")
                        destination_image = process_and_compress_image(file)
                        print(f"Image processed successfully: {len(destination_image)} bytes")
                    except Exception as e:
                        print(f"Image processing error: {e}")
                        flash(f'Image processing failed: {str(e)}', 'warning')
                        # Continue without image
            
            # Check if destination exists
            cursor.execute(
                "SELECT Dest_Id FROM tourist_destination WHERE LOWER(DName) = LOWER(%s) AND LOWER(DLocation) = LOWER(%s)",
                (destination_name, destination_location)
            )
            existing = cursor.fetchone()
            
            if existing:
                dest_id = existing['Dest_Id']
                print(f"Found existing destination with ID: {dest_id}")
                
                # Update with image if provided
                if destination_image:
                    cursor.execute(
                        "UPDATE tourist_destination SET Destination_pic = %s WHERE Dest_Id = %s",
                        (destination_image, dest_id)
                    )
                
                # Add new destination types (avoid duplicates)
                for dest_type in selected_types:
                    try:
                        cursor.execute(
                            "INSERT IGNORE INTO destination_type (td_ID, Type) VALUES (%s, %s)",
                            (dest_id, dest_type)
                        )
                        print(f"Added type '{dest_type}' to existing destination {dest_id}")
                    except Exception as e:
                        print(f"Error adding type {dest_type}: {e}")
                
                connection.commit()
                flash('Image and destination types added to existing destination!', 'info')
            else:
                # Create new destination
                if destination_image:
                    cursor.execute("""
                        INSERT INTO tourist_destination 
                        (DName, DLocation, Category, Best_Season, Activity_Level, Destination_pic,
                         user_submitted, submitted_by, admin_approved)
                        VALUES (%s, %s, 'Mid-Range', 'Year-Round', 'Medium', %s, 1, %s, 0)
                    """, (destination_name, destination_location, destination_image, user_id))
                else:
                    cursor.execute("""
                        INSERT INTO tourist_destination 
                        (DName, DLocation, Category, Best_Season, Activity_Level, 
                         user_submitted, submitted_by, admin_approved)
                        VALUES (%s, %s, 'Mid-Range', 'Year-Round', 'Medium', 1, %s, 0)
                    """, (destination_name, destination_location, user_id))
                
                dest_id = cursor.lastrowid
                print(f"Created new destination with ID: {dest_id}")
                
                # Insert destination types
                for dest_type in selected_types:
                    try:
                        cursor.execute(
                            "INSERT INTO destination_type (td_ID, Type) VALUES (%s, %s)",
                            (dest_id, dest_type)
                        )
                        print(f"Added type '{dest_type}' to new destination {dest_id}")
                    except Exception as e:
                        print(f"Error adding type {dest_type}: {e}")
                        # Don't fail the entire operation for type insertion errors
                
                connection.commit()
        
        # Check for duplicate review
        cursor.execute(
            "SELECT review_id FROM review WHERE RUser_id = %s AND Dest_Id = %s",
            (user_id, dest_id)
        )
        if cursor.fetchone():
            flash('You have already reviewed this destination.', 'warning')
            return redirect(url_for('reviews'))
        
        # Insert review
        cursor.execute("""
            INSERT INTO review (RUser_id, Dest_Id, review, Rating, Review_status)
            VALUES (%s, %s, %s, %s, 'Pending')
        """, (user_id, dest_id, review_text, rating))
        
        review_id = cursor.lastrowid
        
        # Add source
        cursor.execute(
            "INSERT INTO source_review (SReview_id, source) VALUES (%s, %s)",
            (review_id, source)
        )
        
        connection.commit()
        print(f"Created review with ID: {review_id}")
        
        # Success message
        if destination_type == 'new':
            types_text = ", ".join(selected_types) if 'selected_types' in locals() else ""
            flash(f'Review and new destination submitted successfully! Types: {types_text}. Both will be reviewed by admin.', 'success')
        else:
            flash('Review submitted successfully! It will be reviewed by admin.', 'success')
        
        return redirect(url_for('reviews'))
        
    except mysql.connector.Error as db_err:
        print(f"Database error in add_review: {db_err}")
        if connection:
            connection.rollback()
        flash(f'Database error: Please try again.', 'error')
        return redirect(url_for('reviews'))
        
    except Exception as e:
        print(f"Error in add_review: {e}")
        import traceback
        traceback.print_exc()
        if connection:
            connection.rollback()
        flash(f'Error submitting review: {str(e)}', 'error')
        return redirect(url_for('reviews'))
        
    finally:
        if connection and connection.is_connected():
            if cursor:
                cursor.close()
            connection.close()

@app.route('/debug/functions')
@admin_required
def debug_functions():
    """Debug route to test all MySQL functions"""
    try:
        # Test all functions with sample data
        test_query = """
        SELECT 
            td.Dest_Id,
            td.DName,
            td.Avg_Rating,
            get_rating_category(td.Avg_Rating) as rating_category,
            count_approved_reviews(td.Dest_Id) as approved_count,
            get_destination_popularity(td.Dest_Id) as popularity,
            calculate_sentiment_score(td.Dest_Id) as sentiment
        FROM tourist_destination td
        ORDER BY td.Avg_Rating DESC
        LIMIT 10
        """
        
        results = db.execute_query(test_query) or []
        
        html = "<h1>MySQL Functions Test Results</h1>"
        html += "<p>Testing all 4 MySQL functions:</p>"
        html += "<table border='1' style='border-collapse: collapse; width: 100%;'>"
        html += "<tr style='background: #f0f0f0;'>"
        html += "<th>ID</th><th>Name</th><th>Rating</th><th>Category (Function)</th>"
        html += "<th>Approved Reviews (Function)</th><th>Popularity (Function)</th><th>Sentiment (Function)</th>"
        html += "</tr>"
        
        for result in results:
            html += f"<tr>"
            html += f"<td>{result['Dest_Id']}</td>"
            html += f"<td>{result['DName']}</td>"
            html += f"<td>{result['Avg_Rating']}</td>"
            html += f"<td><strong style='color: blue;'>{result['rating_category']}</strong></td>"
            html += f"<td><strong style='color: green;'>{result['approved_count']}</strong></td>"
            html += f"<td><strong style='color: orange;'>{result['popularity']}</strong></td>"
            html += f"<td><strong style='color: purple;'>{result['sentiment']}</strong></td>"
            html += f"</tr>"
        
        html += "</table>"
        html += "<br><p><strong>All functions are working if you see colored values above!</strong></p>"
        html += "<br><a href='/destinations'>Back to Destinations</a>"
        html += " | <a href='/admin/dashboard'>Admin Dashboard</a>"
        
        return html
        
    except Exception as e:
        return f"<h1>Function Test Error</h1><p><strong>Error:</strong> {str(e)}</p><p>Make sure all functions are created in your database.</p>"

# Helper functions for image processing
def allowed_file(filename):
    """Check if file extension is allowed"""
    if not filename:
        return False
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def process_and_compress_image(file, max_size_mb=5):
    """Process and compress image with better error handling"""
    try:
        # Reset file pointer to beginning
        file.seek(0)
        
        # Check file size first
        file.seek(0, 2)  # Seek to end
        file_size = file.tell()
        file.seek(0)  # Reset to beginning
        
        if file_size > max_size_mb * 1024 * 1024:
            raise ValueError(f"File size ({file_size / 1024 / 1024:.1f}MB) exceeds limit ({max_size_mb}MB)")
        
        print(f"Processing image: {file_size / 1024:.1f}KB")
        
        # Open and process image
        img = Image.open(file.stream)
        
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            if img.mode in ('RGBA', 'LA'):
                background.paste(img, mask=img.split()[-1])
            img = background
        
        # Resize if too large (max 800x600)
        max_dimensions = (800, 600)
        original_size = img.size
        
        # Only resize if image is larger than max dimensions
        if img.size[0] > max_dimensions[0] or img.size[1] > max_dimensions[1]:
            img.thumbnail(max_dimensions, Image.Resampling.LANCZOS)
            print(f"Image resized from {original_size} to {img.size}")
        
        # Compress and save to bytes with progressive JPEG
        output = io.BytesIO()
        img.save(output, format='JPEG', quality=85, optimize=True, progressive=True)
        
        image_data = output.getvalue()
        
        # Check if compressed image is reasonable size (max 500KB for database)
        if len(image_data) > 500 * 1024:
            # Re-compress with lower quality
            output = io.BytesIO()
            img.save(output, format='JPEG', quality=70, optimize=True, progressive=True)
            image_data = output.getvalue()
        
        print(f"Image compressed to {len(image_data) / 1024:.1f}KB")
        return image_data
        
    except Exception as e:
        print(f"Error in process_and_compress_image: {e}")
        raise e

# Helper functions for image processing


@app.route('/approve_review/<int:review_id>')
@admin_required
def approve_review(review_id):
    """Admin approve review"""
    try:
        update_query = "UPDATE review SET Review_Status = 'Approved' WHERE review_id = %s"
        db.execute_query(update_query, (review_id,))
        flash('Review approved successfully!', 'success')
    except Exception as e:
        flash(f'Error approving review: {str(e)}', 'danger')
    
    return redirect(url_for('reviews'))

@app.route('/reject_review/<int:review_id>')
@admin_required
def reject_review(review_id):
    """Admin reject review"""
    try:
        update_query = "UPDATE review SET Review_Status = 'Rejected' WHERE review_id = %s"
        db.execute_query(update_query, (review_id,))
        flash('Review rejected.', 'info')
    except Exception as e:
        flash(f'Error rejecting review: {str(e)}', 'danger')
    
    return redirect(url_for('reviews'))

# API routes
@app.route('/api/destinations')
@login_required
def api_destinations():
    """API endpoint for destinations"""
    try:
        query = """
        SELECT td.*, GROUP_CONCAT(DISTINCT dt.Type SEPARATOR ', ') AS Types
        FROM tourist_destination td
        LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
        GROUP BY td.Dest_Id
        ORDER BY td.Avg_Rating DESC
        """
        destinations = db.execute_query(query) or []
        return jsonify(destinations)
    except Exception as e:
        return jsonify({'error': str(e)}), 500



if __name__ == '__main__':
    # Initialize database manager
    db = DatabaseManager()

    
    # Test database connection
    try:
        test_conn = db.get_connection()
        if test_conn:
            print("✅ Database connection successful!")
            test_conn.close()
        else:
            print("❌ Database connection failed!")
    except Exception as e:
        print(f"❌ Database connection error: {e}")
    
    app.run(debug=True, host='0.0.0.0', port=5000)