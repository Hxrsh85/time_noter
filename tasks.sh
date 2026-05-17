#!/bin/bash

# Navigate to script directory
cd "$(dirname "$0")"

# Find an available port starting from 9999
find_free_port() {
    local port=9999
    while :; do
        # Check if port is in use (python for portability)
        python3 -c "import socket; s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.bind(('', $port)); s.close()" 2>/dev/null
        if [ $? -eq 0 ]; then
            echo $port
            return
        fi
        echo "Port $port is busy, trying next..." >&2
        ((port++))
    done
}

# cleanup function
cleanup() {
    echo ""
    echo "Stopping backend server..."
    kill $PID 2>/dev/null
    
    echo "Closing frontend tabs..."
    # Best-effort attempt to close the tab in common macOS browsers
    osascript -e "
    try
        tell application \"Google Chrome\" to close (every tab of every window whose URL contains \"localhost:$PORT\")
    end try
    try
        tell application \"Safari\" 
            set winList to every window
            repeat with w in winList
                 close (every tab of w whose URL contains \"localhost:$PORT\")
            end repeat
    end try
    try
        tell application \"Arc\" to close (every tab of every window whose URL contains \"localhost:$PORT\")
    end try
    " 2>/dev/null
    
    exit
}

# Trap SIGINT (Ctrl+C)
trap cleanup SIGINT

# Create venv if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate venv
source venv/bin/activate

# Install dependencies only if Flask is not installed
# This makes subsequent runs much faster
python3 -c "import flask" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "Installing dependencies..."
    pip install -r requirements.txt
    if [ $? -ne 0 ]; then
        echo "Failed to install dependencies."
        exit 1
    fi
else
    echo "Dependencies already installed. Skipping pip install."
fi

# Find free port
PORT=$(find_free_port)

# Start server in background
echo "Starting server on port $PORT..."
export PORT=$PORT
python app.py &
PID=$!

# Wait a moment for server to start
sleep 2

# Open browser
echo "Opening http://localhost:$PORT"
open "http://localhost:$PORT"

# Wait for user to stop
echo "Press Ctrl+C to stop."
wait $PID
