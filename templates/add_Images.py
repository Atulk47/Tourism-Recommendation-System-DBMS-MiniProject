import mysql.connector
from PIL import Image
import io

def add_image_to_destination(dest_id, image_path):
    """Add image to existing destination"""
    
    # Database connection (update with your credentials)
    connection = mysql.connector.connect(
        host='localhost',
        user='root',  # your username
        password='infinitystone@5',  # your password
        database='tourismdb'  # your database name
    )
    
    try:
        # Process the image
        with Image.open(image_path) as img:
            # Convert to RGB if needed
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                if img.mode in ('RGBA', 'LA'):
                    background.paste(img, mask=img.split()[-1])
                img = background
            
            # Resize if too large (max 800x600)
            max_size = (800, 600)
            img.thumbnail(max_size, Image.Resampling.LANCZOS)
            
            # Convert to binary data
            output = io.BytesIO()
            img.save(output, format='JPEG', quality=85, optimize=True)
            image_data = output.getvalue()
        
        # Insert into database
        cursor = connection.cursor()
        query = "UPDATE tourist_destination SET Destination_pic = %s WHERE Dest_Id = %s"
        cursor.execute(query, (image_data, dest_id))
        connection.commit()
        
        print(f"✅ Image added successfully to destination {dest_id}")
        print(f"📊 Image size: {len(image_data)} bytes")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        connection.rollback()
    
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

# Usage examples:
if __name__ == "__main__":
    # Add images to specific destinations
    add_image_to_destination(1, "download.jpeg")  # Eiffel Tower
    add_image_to_destination(2, "download.jpeg")     # Goa Beaches
 # Mysore Palace