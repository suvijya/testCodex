"""
SonicNet API Server
Provides REST API endpoints for client interfaces to interact with
GGWave transport, BLE discovery, and HTTP ("UDP") connections
"""

import json
import threading
import time
import logging
import random
from typing import Dict, List, Any, Optional
from flask import Flask, request, jsonify
from flask_cors import CORS

from sonicwave.ggwave_transport import GGWaveTransport
from sonicwave.ble_transport import BLETransport
from sonicwave.packet import EmergencyPacket

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("sonicnet_api.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("SonicNetAPI")

# Initialize Flask app
app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

# Global state
ggwave_transport = None
ble_transport = None
received_packets = []
active_connections = {
    "http": [],
    "ggwave": [],
    "ble": []
}
http_messages = []  # Messages received over HTTP/"UDP"

# Lock for thread safety when accessing shared state
state_lock = threading.Lock()

def initialize_transports():
    """Initialize all transport mechanisms"""
    global ggwave_transport, ble_transport

    # Initialize GGWave transport
    ggwave_transport = GGWaveTransport(on_packet_received=handle_ggwave_packet)
    if ggwave_transport.initialize():
        ggwave_transport.start_receiving()
        logger.info("GGWave transport initialized and receiving")
    else:
        logger.error("Failed to initialize GGWave transport")

    # Initialize BLE transport
    ble_transport = BLETransport(on_packet_received=handle_ble_packet)
    ble_transport.start_listening()
    logger.info("BLE transport initialized and listening")

    # Start simulation thread for demo purposes
    simulation_thread = threading.Thread(target=simulate_activity, daemon=True)
    simulation_thread.start()

def handle_ggwave_packet(packet: EmergencyPacket):
    """Handler for received GGWave packets"""
    with state_lock:
        packet_data = {
            "id": packet.packet_id,
            "type": packet.emergency_type,
            "message": packet.message,
            "location": packet.location,
            "timestamp": time.time(),
            "transport": "ggwave"
        }
        received_packets.append(packet_data)
        active_connections["ggwave"].append({
            "id": f"sonic-{len(active_connections['ggwave'])}",
            "status": "active",
            "timestamp": time.time(),
            "details": f"Audio link established - {packet.emergency_type}"
        })
    logger.info(f"GGWave packet received: {packet.message}")

def handle_ble_packet(packet: EmergencyPacket):
    """Handler for received BLE packets"""
    with state_lock:
        packet_data = {
            "id": packet.packet_id,
            "type": packet.emergency_type,
            "message": packet.message,
            "location": packet.location,
            "timestamp": time.time(),
            "transport": "ble"
        }
        received_packets.append(packet_data)
    logger.info(f"BLE packet received: {packet.message}")

def simulate_activity():
    """
    Simulates periodic activity for demo purposes:
    - HTTP/"UDP" connections and messages
    - Occasional GGWave packets
    """
    http_connection_types = ["mesh-node", "gateway", "relay", "direct"]
    emergency_types = ["MEDICAL", "FIRE", "SECURITY", "EVACUATION", "SHELTER", "WEATHER"]

    while True:
        try:
            # Simulate HTTP/"UDP" connections
            with state_lock:
                # Random chance to add a new connection
                if len(active_connections["http"]) < 5 and random.random() < 0.1:
                    conn_type = random.choice(http_connection_types)
                    conn_id = f"udp-{int(time.time())}"
                    active_connections["http"].append({
                        "id": conn_id,
                        "type": conn_type,
                        "status": "connected",
                        "timestamp": time.time(),
                        "address": f"192.168.{random.randint(0, 255)}.{random.randint(1, 254)}"
                    })

                    # Add a message for this connection
                    http_messages.append({
                        "id": f"msg-{int(time.time())}",
                        "connection_id": conn_id,
                        "content": f"Status update from {conn_type} node",
                        "timestamp": time.time(),
                        "direction": "incoming"
                    })

                # Simulate message on existing connection
                if active_connections["http"] and random.random() < 0.05:
                    conn = random.choice(active_connections["http"])
                    http_messages.append({
                        "id": f"msg-{int(time.time())}",
                        "connection_id": conn["id"],
                        "content": f"Network status: {random.randint(3, 10)} nodes active",
                        "timestamp": time.time(),
                        "direction": "incoming" if random.random() > 0.5 else "outgoing"
                    })

                # Occasionally simulate a GGWave emergency packet if none received
                if random.random() < 0.02:
                    emergency_type = random.choice(emergency_types)
                    fake_packet = EmergencyPacket(
                        emergency_type=emergency_type,
                        message=f"Simulated {emergency_type.lower()} situation for demo purposes",
                        location={"description": "Demo Location", "lat": 34.05, "lng": -118.25}
                    )
                    handle_ggwave_packet(fake_packet)

            # Sleep between simulation events
            time.sleep(5)
        except Exception as e:
            logger.error(f"Error in simulation thread: {e}")
            time.sleep(10)

# API Routes
@app.route('/api/status', methods=['GET'])
def get_status():
    """Get overall system status"""
    with state_lock:
        return jsonify({
            "status": "online",
            "transports": {
                "ggwave": ggwave_transport is not None,
                "ble": ble_transport is not None,
                "http": True  # Always available
            },
            "active_connections": {
                "ggwave": len(active_connections["ggwave"]),
                "ble": len(active_connections["ble"]),
                "http": len(active_connections["http"])
            },
            "packets_received": len(received_packets),
            "timestamp": time.time()
        })

@app.route('/api/packets', methods=['GET'])
def get_packets():
    """Get all received packets"""
    with state_lock:
        return jsonify({
            "packets": received_packets
        })

@app.route('/api/ggwave/send', methods=['POST'])
def send_ggwave():
    """Send a GGWave packet"""
    data = request.json
    if not data or not isinstance(data, dict):
        return jsonify({"error": "Invalid request data"}), 400

    try:
        # Create and send packet
        packet = EmergencyPacket(
            emergency_type=data.get("type", "GENERAL"),
            message=data.get("message", "Emergency message"),
            location=data.get("location", {"description": "Unknown location"})
        )

        if ggwave_transport and ggwave_transport.send_packet(packet):
            return jsonify({
                "success": True,
                "message": "GGWave packet sent successfully",
                "packet_id": packet.packet_id
            })
        else:
            return jsonify({
                "success": False,
                "message": "Failed to send GGWave packet"
            }), 500
    except Exception as e:
        logger.error(f"Error sending GGWave packet: {e}")
        return jsonify({
            "success": False,
            "message": f"Error: {str(e)}"
        }), 500

@app.route('/api/ble/devices', methods=['GET'])
def get_ble_devices():
    """Get discovered BLE devices"""
    if ble_transport:
        return jsonify({
            "devices": list(ble_transport.discovered_devices.values()),
            "scan_count": ble_transport.scan_count,
            "last_scan": ble_transport.last_scan_time,
            "is_scanning": ble_transport.is_scanning
        })
    return jsonify({"error": "BLE transport not initialized"}), 500

@app.route('/api/ble/scan', methods=['POST'])
def trigger_ble_scan():
    """Trigger a BLE scan"""
    if not ble_transport:
        return jsonify({"error": "BLE transport not initialized"}), 500

    # Since the actual scanning happens in a background thread,
    # we just indicate that a scan was requested
    return jsonify({
        "success": True,
        "message": "BLE scan triggered",
        "current_devices": len(ble_transport.discovered_devices)
    })

@app.route('/api/http/connections', methods=['GET'])
def get_http_connections():
    """Get active HTTP/"UDP" connections"""
    with state_lock:
        return jsonify({
            "connections": active_connections["http"]
        })

@app.route('/api/http/messages', methods=['GET'])
def get_http_messages():
    """Get HTTP/"UDP" messages"""
    with state_lock:
        return jsonify({
            "messages": http_messages
        })

@app.route('/api/http/send', methods=['POST'])
def send_http_message():
    """Send a message over HTTP/"UDP" connection"""
    data = request.json
    if not data or not isinstance(data, dict):
        return jsonify({"error": "Invalid request data"}), 400

    try:
        connection_id = data.get("connection_id")
        message = data.get("message", "Status update")

        # Validate connection exists
        valid_connection = False
        with state_lock:
            for conn in active_connections["http"]:
                if conn["id"] == connection_id:
                    valid_connection = True
                    break

        if not valid_connection:
            return jsonify({"error": "Invalid connection ID"}), 400

        # Add the message
        with state_lock:
            http_messages.append({
                "id": f"msg-{int(time.time())}",
                "connection_id": connection_id,
                "content": message,
                "timestamp": time.time(),
                "direction": "outgoing"
            })

        return jsonify({
            "success": True,
            "message": "Message sent successfully"
        })
    except Exception as e:
        logger.error(f"Error sending HTTP message: {e}")
        return jsonify({
            "success": False,
            "message": f"Error: {str(e)}"
        }), 500

@app.route('/api/connections', methods=['GET'])
def get_all_connections():
    """Get all active connections across all transport types"""
    with state_lock:
        return jsonify({
            "connections": active_connections
        })

if __name__ == '__main__':
    # Initialize all transports before starting the server
    initialize_transports()

    # Start the Flask server
    app.run(host='0.0.0.0', port=5050)
