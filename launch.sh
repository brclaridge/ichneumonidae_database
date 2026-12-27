#!/bin/bash
# Launch Ichneumonidae Database web app and open in browser

PROJECT_DIR="$(dirname "$(readlink -f "$0")")"
PORT=5001
URL="http://localhost:$PORT"

# Kill any existing instance of THIS app on the port (not unrelated services)
if lsof -ti :$PORT >/dev/null 2>&1; then
    for pid in $(lsof -ti :$PORT); do
        cmdline=$(ps -p "$pid" -o args= 2>/dev/null)
        if echo "$cmdline" | grep -q "admin_app.py"; then
            kill "$pid" 2>/dev/null
        fi
    done
    sleep 1
fi

# Start Flask in the background
cd "$PROJECT_DIR"
python3 admin_app.py &
SERVER_PID=$!

# Wait for the server to be ready
for i in $(seq 1 30); do
    if curl -s "$URL" >/dev/null 2>&1; then
        break
    fi
    sleep 0.3
done

# Open in default browser
xdg-open "$URL" 2>/dev/null

# Keep running until the server exits
wait $SERVER_PID
