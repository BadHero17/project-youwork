CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    keycloak_id VARCHAR(64) UNIQUE NOT NULL,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    age INTEGER NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'free' CHECK (role IN ('free', 'premium', 'moderator')),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS exercises (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL,
    muscle_group VARCHAR(50) NOT NULL,
    equipment VARCHAR(50) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS posts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(150) NOT NULL,
    notes TEXT NULL,
    workout_date TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    likes_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS workout_sets (
    id SERIAL PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id) ON DELETE RESTRICT,
    set_number INTEGER NOT NULL,
    reps INTEGER NOT NULL CHECK (reps > 0),
    weight_kg NUMERIC(6, 2) NOT NULL CHECK (weight_kg >= 0)
);

CREATE TABLE IF NOT EXISTS subscriptions (
    follower_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    followee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    PRIMARY KEY (follower_id, followee_id),
    CHECK (follower_id <> followee_id)
);

CREATE TABLE IF NOT EXISTS post_likes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, post_id)
);

CREATE TABLE IF NOT EXISTS post_comments (
    id SERIAL PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content VARCHAR(500) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_posts_user_date ON posts(user_id, workout_date DESC);
CREATE INDEX IF NOT EXISTS idx_workout_sets_post ON workout_sets(post_id);
CREATE INDEX IF NOT EXISTS idx_post_comments_post ON post_comments(post_id);

-- Initial Exercise Catalog Seed
INSERT INTO exercises (name, muscle_group, equipment, is_active) VALUES
    ('Barbell Bench Press', 'Chest', 'Barbell', TRUE),
    ('Incline Dumbbell Press', 'Chest', 'Dumbbells', TRUE),
    ('Barbell Back Squat', 'Legs', 'Barbell', TRUE),
    ('Romanian Deadlift', 'Legs', 'Barbell', TRUE),
    ('Conventional Deadlift', 'Back', 'Barbell', TRUE),
    ('Pull-Ups', 'Back', 'Bodyweight', TRUE),
    ('Overhead Barbell Press', 'Shoulders', 'Barbell', TRUE),
    ('Lateral Raises', 'Shoulders', 'Dumbbells', TRUE),
    ('Barbell Bicep Curl', 'Arms', 'Barbell', TRUE),
    ('Tricep Rope Pushdown', 'Arms', 'Cable Machine', TRUE)
ON CONFLICT (name) DO NOTHING;