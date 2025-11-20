---TABLE CREATION -----

CREATE TABLE user (
    User_id INT AUTO_INCREMENT PRIMARY KEY,
    User_Name VARCHAR(100) NOT NULL,
    Age INT,
    Location VARCHAR(100),
    Preference ENUM('Historical', 'Adventure', 'Beach-type', 'Religious', 'Entertainment') DEFAULT 'Historical',
    Travel_style ENUM('Solo', 'Group', 'Family') DEFAULT 'Solo',
    Budget_Type ENUM('Budget', 'Mid-Range', 'Luxury', 'Premium') DEFAULT 'Mid-Range',
    bio TEXT,
    email VARCHAR(255),
    phone VARCHAR(20),
    profile_created TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);



CREATE TABLE auth_users (
    auth_user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('user', 'admin') DEFAULT 'user',
    linked_user_id INT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP NULL,
    FOREIGN KEY (linked_user_id) REFERENCES user(User_id) ON DELETE SET NULL
);



CREATE TABLE tourist_destination (
    Dest_Id INT AUTO_INCREMENT PRIMARY KEY,
    DName VARCHAR(255) NOT NULL,
    DLocation VARCHAR(255) NOT NULL,
    Category ENUM('Budget', 'Mid-Range', 'Luxury', 'Premium') DEFAULT 'Mid-Range',
    Best_Season ENUM('Spring', 'Summer', 'Autumn', 'Winter', 'Year-Round') DEFAULT 'Year-Round',
    Activity_Level ENUM('Low', 'Medium', 'High') DEFAULT 'Medium',
    Avg_Rating DECIMAL(3,2) DEFAULT 0.00,
    Destination_pic MEDIUMBLOB,
    user_submitted BOOLEAN DEFAULT FALSE,
    submitted_by INT,
    admin_approved BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (submitted_by) REFERENCES user(User_id) ON DELETE SET NULL
);



CREATE TABLE destination_type (
    td_ID INT NOT NULL,
    Type ENUM('Historical', 'Beach-type', 'Adventure', 'Religious', 'Entertainment') NOT NULL,
    PRIMARY KEY (td_ID, Type),
    FOREIGN KEY (td_ID) REFERENCES tourist_destination(Dest_Id) ON DELETE CASCADE
);



CREATE TABLE review (
    review_id INT AUTO_INCREMENT PRIMARY KEY,
    RUser_id INT NOT NULL,
    Dest_Id INT NOT NULL,
    review TEXT NOT NULL,
    Rating INT CHECK (Rating >= 1 AND Rating <= 5),
    Review_Status ENUM('Pending', 'Approved', 'Rejected') DEFAULT 'Pending',
    review_date DATE DEFAULT (CURDATE()),
    review_time TIME DEFAULT (CURTIME()),
    FOREIGN KEY (RUser_id) REFERENCES user(User_id) ON DELETE CASCADE,
    FOREIGN KEY (Dest_Id) REFERENCES tourist_destination(Dest_Id) ON DELETE CASCADE
);



CREATE TABLE source_review (
    SReview_id INT NOT NULL,
    source ENUM('In-Person', 'Google-Review', 'Trip-Advisor', 'Instagram', 'Youtube') DEFAULT 'In-Person',
    PRIMARY KEY (SReview_id),
    FOREIGN KEY (SReview_id) REFERENCES review(review_id) ON DELETE CASCADE
);



CREATE TABLE recommendation (
    recommendation_id INT AUTO_INCREMENT PRIMARY KEY,
    reason TEXT,
    generated_data TEXT,
    Status ENUM('Active', 'Dismissed') DEFAULT 'Active',
    REUser_id INT NOT NULL,
    REDestination_id INT NOT NULL,
    FOREIGN KEY (REUser_id) REFERENCES user(User_id) ON DELETE CASCADE,
    FOREIGN KEY (REDestination_id) REFERENCES tourist_destination(Dest_Id) ON DELETE CASCADE
);




-----FUNCTIONS-------

DELIMITER //
CREATE FUNCTION get_rating_category(rating DECIMAL(3,2))
RETURNS VARCHAR(20)
DETERMINISTIC
BEGIN
    DECLARE category VARCHAR(20);
    
    IF rating >= 4.5 THEN
        SET category = 'Excellent';
    ELSEIF rating >= 4.0 THEN
        SET category = 'Very Good';
    ELSEIF rating >= 3.0 THEN
        SET category = 'Good';
    ELSEIF rating >= 2.0 THEN
        SET category = 'Average';
    ELSE
        SET category = 'Below Average';
    END IF;
    
    RETURN category;
END//
DELIMITER ;



DELIMITER //
CREATE FUNCTION count_approved_reviews(dest_id INT)
RETURNS INT
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE review_count INT;
    
    SELECT COUNT(*) INTO review_count
    FROM review r
    WHERE r.Dest_Id = dest_id
      AND r.Review_Status = 'Approved';
      
    RETURN review_count;
END//
DELIMITER ;



DELIMITER //
CREATE FUNCTION get_destination_popularity(dest_id INT)
RETURNS INT
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE pop_count INT;
    
    SELECT COUNT(*) INTO pop_count
    FROM recommendation
    WHERE REDestination_id = dest_id
      AND Status = 'Active';
      
    RETURN pop_count;
END//
DELIMITER ;








-----PROCEDURES-----------

DELIMITER //
CREATE PROCEDURE generate_recommendations_for_user(IN input_user_id INT)
BEGIN
    DECLARE user_preference VARCHAR(50);
    DECLARE user_budget VARCHAR(50);
    DECLARE user_travel_style VARCHAR(50);
    
    -- Clear existing recommendations for this user
    DELETE FROM recommendation WHERE REUser_id = input_user_id;
    
    -- Get user preferences
    SELECT Preference, Budget_Type, Travel_style 
    INTO user_preference, user_budget, user_travel_style
    FROM user WHERE User_id = input_user_id;
    
    -- PRIORITY 1: Perfect matches (preference + budget + not reviewed)
    INSERT INTO recommendation (reason, generated_data, Status, REUser_id, REDestination_id)
    SELECT 
        CONCAT('Perfect match: ', user_preference, ' destination within your ', user_budget, ' budget') as reason,
        'Match_Score: 100' as generated_data,
        'Active' as Status,
        input_user_id,
        td.Dest_Id
    FROM tourist_destination td
    JOIN destination_type dt ON td.Dest_Id = dt.td_ID
    WHERE dt.Type = user_preference
    AND td.Category = user_budget
    AND td.admin_approved = TRUE
    AND td.Dest_Id NOT IN (SELECT Dest_Id FROM review WHERE RUser_id = input_user_id)
    ORDER BY td.Avg_Rating DESC
    LIMIT 3;
    
    -- PRIORITY 2: Preference matches (ignore budget if needed)
    INSERT INTO recommendation (reason, generated_data, Status, REUser_id, REDestination_id)
    SELECT 
        CONCAT('Great match: ', user_preference, ' destination (', td.Category, ' budget)') as reason,
        'Match_Score: 80' as generated_data,
        'Active' as Status,
        input_user_id,
        td.Dest_Id
    FROM tourist_destination td
    JOIN destination_type dt ON td.Dest_Id = dt.td_ID
    WHERE dt.Type = user_preference
    AND td.admin_approved = TRUE
    AND td.Dest_Id NOT IN (SELECT Dest_Id FROM review WHERE RUser_id = input_user_id)
    AND td.Dest_Id NOT IN (SELECT REDestination_id FROM recommendation WHERE REUser_id = input_user_id)
    ORDER BY td.Avg_Rating DESC
    LIMIT 3;
    
    -- PRIORITY 3: Budget matches if we still need more
    IF (SELECT COUNT(*) FROM recommendation WHERE REUser_id = input_user_id) < 5 THEN
        INSERT INTO recommendation (reason, generated_data, Status, REUser_id, REDestination_id)
        SELECT 
            CONCAT('Budget-friendly: ', td.Category, ' destination') as reason,
            'Match_Score: 60' as generated_data,
            'Active' as Status,
            input_user_id,
            td.Dest_Id
        FROM tourist_destination td
        WHERE td.Category = user_budget
        AND td.admin_approved = TRUE
        AND td.Dest_Id NOT IN (SELECT Dest_Id FROM review WHERE RUser_id = input_user_id)
        AND td.Dest_Id NOT IN (SELECT REDestination_id FROM recommendation WHERE REUser_id = input_user_id)
        ORDER BY td.Avg_Rating DESC
        LIMIT 3;
    END IF;
    
    -- PRIORITY 4: Highly rated destinations as fallback
    IF (SELECT COUNT(*) FROM recommendation WHERE REUser_id = input_user_id) < 6 THEN
        INSERT INTO recommendation (reason, generated_data, Status, REUser_id, REDestination_id)
        SELECT 
            CONCAT('Popular choice: Highly rated destination') as reason,
            'Match_Score: 70' as generated_data,
            'Active' as Status,
            input_user_id,
            td.Dest_Id
        FROM tourist_destination td
        WHERE td.admin_approved = TRUE
        AND td.Avg_Rating >= 4.0
        AND td.Dest_Id NOT IN (SELECT Dest_Id FROM review WHERE RUser_id = input_user_id)
        AND td.Dest_Id NOT IN (SELECT REDestination_id FROM recommendation WHERE REUser_id = input_user_id)
        ORDER BY td.Avg_Rating DESC
        LIMIT 4;
    END IF;
END //
DELIMITER ;




DELIMITER //
CREATE PROCEDURE get_destination_details(IN dest_id INT)
BEGIN
    SELECT 
        td.*,
        GROUP_CONCAT(DISTINCT dt.Type SEPARATOR ', ') AS Types,
        COUNT(DISTINCT r.review_id) as review_count
    FROM tourist_destination td
    LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
    LEFT JOIN review r ON td.Dest_Id = r.Dest_Id AND r.Review_Status = 'Approved'
    WHERE td.Dest_Id = dest_id
    GROUP BY td.Dest_Id;
END //
DELIMITER ;






----------TRIGGERS----------------
DELIMITER //
CREATE TRIGGER update_avg_rating_after_insert
AFTER INSERT ON review
FOR EACH ROW
BEGIN
    UPDATE tourist_destination 
    SET Avg_Rating = (
        SELECT ROUND(AVG(Rating), 2) 
        FROM review 
        WHERE Dest_Id = NEW.Dest_Id AND Review_Status = 'Approved'
    )
    WHERE Dest_Id = NEW.Dest_Id;
END //
DELIMITER ;



DELIMITER //
CREATE TRIGGER update_avg_rating_after_update
AFTER UPDATE ON review
FOR EACH ROW
BEGIN
    UPDATE tourist_destination 
    SET Avg_Rating = (
        SELECT COALESCE(ROUND(AVG(Rating), 2), 0) 
        FROM review 
        WHERE Dest_Id = NEW.Dest_Id AND Review_Status = 'Approved'
    )
    WHERE Dest_Id = NEW.Dest_Id;
END //
DELIMITER ;



DELIMITER //
CREATE TRIGGER update_avg_rating_after_delete
AFTER DELETE ON review
FOR EACH ROW
BEGIN
    UPDATE tourist_destination 
    SET Avg_Rating = (
        SELECT COALESCE(ROUND(AVG(Rating), 2), 0) 
        FROM review 
        WHERE Dest_Id = OLD.Dest_Id AND Review_Status = 'Approved'
    )
    WHERE Dest_Id = OLD.Dest_Id;
END //
DELIMITER ;

DELIMITER //

CREATE TRIGGER validate_user_age_before_insert
BEFORE INSERT ON user
FOR EACH ROW
BEGIN
    IF NEW.Age < 13 OR NEW.Age > 120 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Age must be between 13 and 120 years';
    END IF;
END //

CREATE TRIGGER validate_user_age_before_update
BEFORE UPDATE ON user
FOR EACH ROW
BEGIN
    IF NEW.Age < 13 OR NEW.Age > 120 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Age must be between 13 and 120 years';
    END IF;
END //

DELIMITER ;




-----COMPLEX QUERIES------------

-- Used in destinations() route
SELECT td.*, 
       GROUP_CONCAT(DISTINCT dt.Type SEPARATOR ', ') AS Types,
       get_rating_category(td.Avg_Rating) AS rating_category,
       count_approved_reviews(td.Dest_Id) AS approved_review_count,
       get_destination_popularity(td.Dest_Id) AS popularity_score
FROM tourist_destination td
LEFT JOIN destination_type dt ON td.Dest_Id = dt.td_ID
WHERE td.admin_approved = TRUE
GROUP BY td.Dest_Id
ORDER BY td.Avg_Rating DESC;



-- Used in user_dashboard() route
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
WHERE r.REUser_id = ? AND r.Status = 'Active'
GROUP BY r.recommendation_id
ORDER BY r.recommendation_id
LIMIT 6;





-- Used in admin_dashboard() route for category analysis
SELECT Category, COUNT(*) as count, AVG(COALESCE(Avg_Rating, 0)) as avg_rating
FROM tourist_destination 
GROUP BY Category;

-- User preference analysis
SELECT Preference, COUNT(*) as count
FROM user 
WHERE Preference IS NOT NULL AND Preference != ''
GROUP BY Preference;

-- Recent activities
SELECT r.review, r.Rating, r.review_date, u.User_Name, td.DName
FROM review r
LEFT JOIN user u ON r.RUser_id = u.User_id
LEFT JOIN tourist_destination td ON r.Dest_Id = td.Dest_Id
ORDER BY r.review_date DESC, r.review_time DESC
LIMIT 5;




-- Used in my_reviews() route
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
WHERE r.RUser_id = ?
GROUP BY r.review_id
ORDER BY r.review_date DESC, r.review_time DESC;




-- Used in my_reviews() route for user statistics
SELECT 
    COUNT(*) as total_reviews,
    AVG(Rating) as avg_rating_given,
    COUNT(CASE WHEN Review_Status = 'Approved' THEN 1 END) as approved_count,
    COUNT(CASE WHEN Review_Status = 'Pending' THEN 1 END) as pending_count,
    COUNT(CASE WHEN Review_Status = 'Rejected' THEN 1 END) as rejected_count
FROM review 
WHERE RUser_id = ?;




---------DATA INSERTION-------------
INSERT INTO user (User_Name, Age, Location, Preference, Travel_style, Budget_Type, email, bio) VALUES
('Alice Johnson', 28, 'New York, USA', 'Historical', 'Solo', 'Mid-Range', 'alice@email.com', 'I love exploring ancient ruins and museums'),
('Bob Smith', 35, 'California, USA', 'Adventure', 'Group', 'Luxury', 'bob@email.com', 'Thrill seeker and mountain climber'),
('Charlie Brown', 22, 'Texas, USA', 'Beach-type', 'Family', 'Budget', 'charlie@email.com', 'Family man who loves beach vacations'),
('Diana Prince', 31, 'Florida, USA', 'Religious', 'Solo', 'Premium', 'diana@email.com', 'Spiritual traveler seeking enlightenment'),
('Eve Wilson', 26, 'Nevada, USA', 'Entertainment', 'Group', 'Mid-Range', 'eve@email.com', 'Party lover and nightlife enthusiast'),
('Frank Miller', 29, 'Oregon, USA', 'Historical', 'Family', 'Budget', 'frank@email.com', 'History teacher who travels with family'),
('Grace Lee', 24, 'Washington, USA', 'Adventure', 'Solo', 'Mid-Range', 'grace@email.com', 'Solo backpacker and hiker'),
('atul', 20, 'Bangalore, India', 'Historical', 'Solo', 'Budget', 'atul@gmail.com', 'I like travelling');



INSERT INTO auth_users (username, email, password_hash, role, linked_user_id) VALUES
('alice_user', 'alice@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1e', 'user', 1),
('bob_user', 'bob@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1f', 'user', 2),
('charlie_user', 'charlie@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1g', 'user', 3),
('diana_user', 'diana@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1h', 'user', 4),
('eve_user', 'eve@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1i', 'user', 5),
('frank_user', 'frank@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1j', 'user', 6),
('grace_user', 'grace@email.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1k', 'user', 7),
('Atulk47', 'atul@gmail.com', '$2b$12$LQv3c1yqBWVHxkd0LQ4YCOdHrv0Jh4bQ2nE8Gd1g.D2M5k3.Q8L1l', 'user', 8),
('admin', 'admin@tourismdb.com', 'admin123', 'admin', NULL);



INSERT INTO tourist_destination (DName, DLocation, Category, Best_Season, Activity_Level, Avg_Rating, admin_approved) VALUES
('Eiffel Tower', 'Paris, France', 'Mid-Range', 'Spring', 'Medium', 4.8, TRUE),
('Goa Beaches', 'Goa, India', 'Budget', 'Winter', 'Low', 4.5, TRUE),
('Grand Canyon', 'Arizona, USA', 'Mid-Range', 'Autumn', 'High', 4.9, TRUE),
('Kashi Vishwanath Temple', 'Varanasi, India', 'Budget', 'Year-Round', 'Medium', 4.7, TRUE),
('Kyoto Temples', 'Kyoto, Japan', 'Luxury', 'Autumn', 'Medium', 4.6, TRUE),
('Bora Bora', 'French Polynesia', 'Premium', 'Year-Round', 'Low', 5.0, TRUE),
('Machu Picchu', 'Peru', 'Mid-Range', 'Summer', 'High', 4.8, TRUE),
('Colosseum', 'Rome, Italy', 'Mid-Range', 'Spring', 'Medium', 4.7, TRUE),
('Mysore Palace', 'Mysore, India', 'Mid-Range', 'Year-Round', 'Medium', 4.0, TRUE),
('Statue of Unity', 'Gujarat, India', 'Mid-Range', 'Year-Round', 'Medium', 4.0, TRUE),
('Taj Mahal', 'Agra, India', 'Mid-Range', 'Winter', 'Medium', 4.9, TRUE),
('Great Wall of China', 'Beijing, China', 'Mid-Range', 'Spring', 'High', 4.8, TRUE),
('Santorini', 'Greece', 'Luxury', 'Summer', 'Low', 4.7, TRUE),
('Maldives', 'Maldives', 'Premium', 'Year-Round', 'Low', 4.9, TRUE),
('Angkor Wat', 'Cambodia', 'Mid-Range', 'Winter', 'Medium', 4.6, TRUE);



INSERT INTO destination_type (td_ID, Type) VALUES
-- Eiffel Tower
(1, 'Historical'),
-- Goa Beaches  
(2, 'Beach-type'),
-- Grand Canyon
(3, 'Adventure'),
-- Kashi Vishwanath Temple
(4, 'Religious'),
(4, 'Historical'),
-- Kyoto Temples
(5, 'Historical'),
(5, 'Religious'),
-- Bora Bora
(6, 'Beach-type'),
-- Machu Picchu
(7, 'Historical'),
(7, 'Adventure'),
-- Colosseum
(8, 'Historical'),
-- Mysore Palace
(9, 'Historical'),
-- Statue of Unity
(10, 'Historical'),
-- Taj Mahal
(11, 'Historical'),
-- Great Wall of China
(12, 'Historical'),
(12, 'Adventure'),
-- Santorini
(13, 'Beach-type'),
-- Maldives
(14, 'Beach-type'),
-- Angkor Wat
(15, 'Historical'),
(15, 'Religious');





INSERT INTO review (RUser_id, Dest_Id, review, Rating, Review_Status, review_date) VALUES
(1, 1, 'Amazing historical landmark! The architecture is breathtaking and the views from the top are incredible.', 5, 'Approved', '2025-01-15'),
(2, 3, 'Incredible adventure destination. The hiking trails are challenging but rewarding. A must-visit for thrill seekers.', 5, 'Approved', '2025-01-16'),
(3, 2, 'Perfect beach destination for families. Very affordable and beautiful. Kids loved the water sports.', 4, 'Approved', '2025-01-17'),
(4, 4, 'Spiritual and peaceful place. A must-visit for religious tourism. The evening aarti was mesmerizing.', 5, 'Approved', '2025-01-18'),
(5, 8, 'Great historical site with amazing entertainment options nearby. Rome never disappoints!', 4, 'Approved', '2025-01-19'),
(8, 9, 'Beautiful palace with rich history. Well maintained and worth visiting. Great architecture and gardens.', 4, 'Approved', '2025-11-06'),
(8, 10, 'Statue was very tall and area was well maintained. Impressive engineering feat. Good facilities for tourists.', 4, 'Approved', '2025-11-06'),
(1, 11, 'The Taj Mahal is absolutely stunning! A symbol of eternal love. Best visited during sunrise.', 5, 'Approved', '2025-02-01'),
(2, 12, 'Great Wall exceeded my expectations. The views are spectacular and the history is fascinating.', 5, 'Approved', '2025-02-02'),
(3, 6, 'Bora Bora is paradise on earth! Crystal clear waters and overwater bungalows are amazing.', 5, 'Approved', '2025-02-03'),
(6, 1, 'Visited with family and everyone loved it. The evening light show is spectacular.', 4, 'Approved', '2025-02-04'),
(7, 7, 'Machu Picchu trek was challenging but absolutely worth it. Ancient Incan architecture is mind-blowing.', 5, 'Approved', '2025-02-05');




INSERT INTO source_review (SReview_id, source) VALUES
(1, 'In-Person'),
(2, 'In-Person'),
(3, 'Google-Review'),
(4, 'In-Person'),
(5, 'Trip-Advisor'),
(6, 'In-Person'),
(7, 'In-Person'),
(8, 'Google-Review'),
(9, 'In-Person'),
(10, 'Trip-Advisor'),
(11, 'In-Person'),
(12, 'In-Person');






