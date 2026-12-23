-- ============================================================================
-- Cloud-Based Bus Pass System - PostgreSQL / Supabase Database Schema
-- Run this script in Supabase SQL Editor (or psql) to provision all tables.
-- ============================================================================

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(160) NOT NULL UNIQUE,
    phone VARCHAR(25) NOT NULL,
    student_id VARCHAR(60) NOT NULL UNIQUE,
    institution VARCHAR(160) NOT NULL,
    department VARCHAR(120) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);
CREATE INDEX IF NOT EXISTS idx_users_student_id ON users (student_id);

CREATE TABLE IF NOT EXISTS routes (
    id SERIAL PRIMARY KEY,
    route_code VARCHAR(30) NOT NULL UNIQUE,
    route_name VARCHAR(160) NOT NULL,
    origin VARCHAR(120) NOT NULL,
    destination VARCHAR(120) NOT NULL,
    distance_km NUMERIC(6, 2) NOT NULL DEFAULT 10.00,
    monthly_fare NUMERIC(8, 2) NOT NULL DEFAULT 350.00,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bus_pass_applications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE RESTRICT,
    applicant_name VARCHAR(120) NOT NULL,
    phone VARCHAR(25) NOT NULL,
    address VARCHAR(255) NOT NULL,
    emergency_contact VARCHAR(120) NOT NULL,
    duration_months INTEGER NOT NULL CHECK (duration_months IN (1, 3, 6, 12)),
    calculated_fare NUMERIC(8, 2) NOT NULL,
    document_filename VARCHAR(255) NOT NULL,
    document_original_name VARCHAR(255) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    admin_remarks VARCHAR(500),
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_applications_user_id ON bus_pass_applications (user_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON bus_pass_applications (status);

CREATE TABLE IF NOT EXISTS bus_passes (
    id SERIAL PRIMARY KEY,
    pass_id VARCHAR(32) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    application_id INTEGER NOT NULL UNIQUE REFERENCES bus_pass_applications(id) ON DELETE CASCADE,
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE RESTRICT,
    verification_token VARCHAR(128) NOT NULL UNIQUE,
    valid_from DATE NOT NULL,
    valid_until DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked')),
    qr_code_data TEXT NOT NULL,
    issued_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bus_passes_pass_id ON bus_passes (pass_id);
CREATE INDEX IF NOT EXISTS idx_bus_passes_user_id ON bus_passes (user_id);

CREATE TABLE IF NOT EXISTS verification_logs (
    id SERIAL PRIMARY KEY,
    pass_id VARCHAR(32) NOT NULL,
    bus_pass_id INTEGER REFERENCES bus_passes(id) ON DELETE SET NULL,
    verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    verification_result VARCHAR(30) NOT NULL CHECK (verification_result IN ('valid', 'expired', 'revoked', 'invalid')),
    notes VARCHAR(255),
    verified_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_verification_logs_pass_id ON verification_logs (pass_id);

CREATE TABLE IF NOT EXISTS bus_tickets (
    id SERIAL PRIMARY KEY,
    ticket_id VARCHAR(32) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE RESTRICT,
    travel_date DATE NOT NULL,
    trip_type VARCHAR(20) NOT NULL CHECK (trip_type IN ('one_way', 'round_trip', 'day_pass')),
    passenger_count INTEGER NOT NULL CHECK (passenger_count BETWEEN 1 AND 5),
    unit_fare NUMERIC(8, 2) NOT NULL,
    total_fare NUMERIC(8, 2) NOT NULL,
    verification_token VARCHAR(128) NOT NULL UNIQUE,
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'cancelled')),
    qr_code_data TEXT NOT NULL,
    booked_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_bus_tickets_ticket_id ON bus_tickets (ticket_id);
CREATE INDEX IF NOT EXISTS idx_bus_tickets_user_id ON bus_tickets (user_id);
