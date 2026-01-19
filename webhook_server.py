"""
Stripe webhook handler for payment confirmation.
Run this alongside your Telegram bot to handle Stripe events.
"""
import stripe
import logging
from flask import Flask, request, jsonify
from config import STRIPE_SECRET_KEY
import user_data

# Configure Stripe
stripe.api_key = STRIPE_SECRET_KEY

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# This is your Stripe webhook secret (you'll get this from Stripe Dashboard)
# Set it in your .env file
import os
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")


@app.route('/webhook/stripe', methods=['POST'])
def stripe_webhook():
    """Handle Stripe webhook events."""
    payload = request.data
    sig_header = request.headers.get('Stripe-Signature')

    try:
        # Verify webhook signature
        event = stripe.Webhook.construct_event(
            payload, sig_header, STRIPE_WEBHOOK_SECRET
        )
    except ValueError as e:
        # Invalid payload
        logger.error(f"Invalid webhook payload: {e}")
        return jsonify({'error': 'Invalid payload'}), 400
    except stripe.error.SignatureVerificationError as e:
        # Invalid signature
        logger.error(f"Invalid webhook signature: {e}")
        return jsonify({'error': 'Invalid signature'}), 400

    # Handle the event
    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
        handle_successful_payment(session)
    else:
        logger.info(f"Unhandled event type: {event['type']}")

    return jsonify({'status': 'success'}), 200


def handle_successful_payment(session):
    """Handle successful payment by unlocking the match for the user."""
    # Extract metadata from the session
    # You'll need to add user_id and match_id to session metadata when creating checkout
    user_id = session.get('metadata', {}).get('user_id')
    match_id = session.get('metadata', {}).get('match_id')
    
    if not user_id or not match_id:
        logger.error(f"Missing metadata in session: {session.id}")
        return
    
    try:
        user_id = int(user_id)
        
        # Unlock the match for the user
        user_data.unlock_match(user_id, match_id, 'stripe')
        
        logger.info(f"Successfully unlocked match {match_id} for user {user_id} after payment")
    except Exception as e:
        logger.error(f"Error processing payment webhook: {e}")


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({'status': 'healthy'}), 200


@app.route('/payment/success', methods=['GET'])
def payment_success():
    """Success page after Stripe payment."""
    return '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Payment Successful</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: Arial, sans-serif;
                display: flex;
                justify-content: center;
                align-items: center;
                min-height: 100vh;
                margin: 0;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            }
            .container {
                text-align: center;
                background: white;
                padding: 40px;
                border-radius: 20px;
                box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                max-width: 400px;
            }
            .success-icon {
                font-size: 80px;
                margin-bottom: 20px;
            }
            h1 {
                color: #4CAF50;
                margin-bottom: 10px;
            }
            p {
                color: #666;
                line-height: 1.6;
            }
            .btn {
                display: inline-block;
                margin-top: 20px;
                padding: 12px 30px;
                background: #667eea;
                color: white;
                text-decoration: none;
                border-radius: 25px;
                transition: background 0.3s;
            }
            .btn:hover {
                background: #764ba2;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="success-icon">✅</div>
            <h1>Payment Successful!</h1>
            <p>Your outcome has been unlocked.</p>
            <p>Return to the Telegram bot to view your betting insight.</p>
            <a href="https://t.me/your_bot_username" class="btn">Open Telegram Bot</a>
        </div>
    </body>
    </html>
    '''


@app.route('/payment/cancel', methods=['GET'])
def payment_cancel():
    """Cancel page after user cancels Stripe payment."""
    return '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Payment Cancelled</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: Arial, sans-serif;
                display: flex;
                justify-content: center;
                align-items: center;
                min-height: 100vh;
                margin: 0;
                background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            }
            .container {
                text-align: center;
                background: white;
                padding: 40px;
                border-radius: 20px;
                box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                max-width: 400px;
            }
            .cancel-icon {
                font-size: 80px;
                margin-bottom: 20px;
            }
            h1 {
                color: #f5576c;
                margin-bottom: 10px;
            }
            p {
                color: #666;
                line-height: 1.6;
            }
            .btn {
                display: inline-block;
                margin-top: 20px;
                padding: 12px 30px;
                background: #f5576c;
                color: white;
                text-decoration: none;
                border-radius: 25px;
                transition: background 0.3s;
            }
            .btn:hover {
                background: #f093fb;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="cancel-icon">❌</div>
            <h1>Payment Cancelled</h1>
            <p>No charges were made.</p>
            <p>You can try again anytime from the Telegram bot.</p>
            <a href="https://t.me/your_bot_username" class="btn">Back to Telegram Bot</a>
        </div>
    </body>
    </html>
    '''


if __name__ == '__main__':
    # For local testing
    app.run(host='0.0.0.0', port=5000, debug=True)
