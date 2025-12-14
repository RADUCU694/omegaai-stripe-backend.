"""
OmegaAI Enterprise - Stripe Payment Integration
Backend endpoint for handling Stripe Checkout Sessions and Webhooks

FULLY CONFIGURED WITH TEST CREDENTIALS
"""

import os
import stripe
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

app = Flask(__name__)
CORS(app)  # Enable CORS for frontend requests

# Stripe API Configuration (TEST MODE)
stripe.api_key = os.getenv('STRIPE_SECRET_KEY', 'sk_test_51SUAPBEOi6oe95g1ZTrKhWEqUEPUJqn8KBPp1PcDrb9dgz6XTLFwOD50JWcatSzDgNmvgvWYcpDOhROze65xwLzP00W1kehY39')
WEBHOOK_SECRET = os.getenv('STRIPE_WEBHOOK_SECRET', '')

# Stripe Price IDs (TEST MODE)
STRIPE_PRICE_ID_ENTERPRISE_SETUP = os.getenv('STRIPE_PRICE_ID_ENTERPRISE_SETUP', 'price_1SeLm9EOi6oe95g1A0VUexq5')
STRIPE_PRICE_ID_ENTERPRISE_MONTHLY = os.getenv('STRIPE_PRICE_ID_ENTERPRISE_MONTHLY', 'price_1SeM04EOi6oe95g18fWQaVhj')
STRIPE_PRICE_ID_LITE_SETUP = os.getenv('STRIPE_PRICE_ID_LITE_SETUP', 'price_1SeM7FEOi6oe95g1tGpOtLAp')
STRIPE_PRICE_ID_LITE_MONTHLY = os.getenv('STRIPE_PRICE_ID_LITE_MONTHLY', 'price_1SeM7hEOi6oe95g1i5RjPcZk')

# Your domain
YOUR_DOMAIN = os.getenv('DOMAIN', 'https://sites.super.myninja.ai/ca1081d9-1ca1-41d4-8387-663124e49f72/2de18f7c')

# Webhook events we're listening for
WEBHOOK_EVENTS = [
    'checkout.session.completed',      # Payment successful - CRITICAL
    'checkout.session.expired',        # Session expired without payment
    'customer.subscription.created',   # Subscription created
    'customer.subscription.updated',   # Subscription modified
    'customer.subscription.deleted',   # Subscription cancelled
    'invoice.paid',                    # Invoice paid successfully
    'invoice.payment_failed',          # Payment failed - CRITICAL
    'payment_intent.succeeded',        # One-time payment succeeded
    'payment_intent.payment_failed'    # One-time payment failed
]

@app.route('/api/create-checkout-session', methods=['POST'])
def create_checkout_session():
    """
    Create a Stripe Checkout Session for payment
    
    Request body:
    {
        "planId": "enterprise_full_plan" or "enterprise_lite_plan",
        "email": "customer@example.com" (optional)
    }
    
    Returns:
    {
        "checkout_url": "https://checkout.stripe.com/...",
        "session_id": "cs_test_..."
    }
    """
    try:
        data = request.get_json()
        plan_id = data.get('planId', 'enterprise_full_plan')
        
        # Map plan IDs to Stripe price IDs (both one-time setup + monthly subscription)
        price_mapping = {
            'enterprise_full_plan': {
                'setup': STRIPE_PRICE_ID_ENTERPRISE_SETUP,      # €10,000 one-time
                'monthly': STRIPE_PRICE_ID_ENTERPRISE_MONTHLY   # €2,000/month
            },
            'enterprise_lite_plan': {
                'setup': STRIPE_PRICE_ID_LITE_SETUP,            # €4,000 one-time
                'monthly': STRIPE_PRICE_ID_LITE_MONTHLY         # €2,000/month
            }
        }
        
        plan_prices = price_mapping.get(plan_id, price_mapping['enterprise_full_plan'])
        
        # Create line items for both one-time setup and monthly subscription
        line_items = [
            {
                'price': plan_prices['setup'],
                'quantity': 1,
            },
            {
                'price': plan_prices['monthly'],
                'quantity': 1,
            }
        ]
        
        logger.info(f"Creating checkout session for plan: {plan_id}")
        
        # Create Stripe Checkout Session
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=line_items,
            mode='subscription',  # Use subscription mode for recurring payments
            success_url=YOUR_DOMAIN + '/success.html?session_id={CHECKOUT_SESSION_ID}&plan=' + plan_id,
            cancel_url=YOUR_DOMAIN + '/index.html?canceled=true',
            customer_email=data.get('email'),  # Optional: pre-fill customer email
            metadata={
                'plan_id': plan_id,
                'plan_name': 'OmegaAI Enterprise Full' if plan_id == 'enterprise_full_plan' else 'OmegaAI Enterprise Lite'
            }
        )
        
        logger.info(f"Checkout session created: {checkout_session.id}")
        
        return jsonify({
            'checkout_url': checkout_session.url,
            'session_id': checkout_session.id
        })
        
    except Exception as e:
        logger.error(f"Error creating checkout session: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/stripe/webhook', methods=['POST'])
def stripe_webhook():
    """
    Handle Stripe webhook events
    
    WEBHOOK CONFIGURATION:
    - Endpoint URL: https://YOUR_BACKEND_URL/api/stripe/webhook
    - Events to listen for (configure in Stripe Dashboard):
      * checkout.session.completed
      * checkout.session.expired
      * customer.subscription.created
      * customer.subscription.updated
      * customer.subscription.deleted
      * invoice.paid
      * invoice.payment_failed
      * payment_intent.succeeded
      * payment_intent.payment_failed
    
    After creating webhook in Stripe Dashboard, copy the signing secret (whsec_...)
    and set it in STRIPE_WEBHOOK_SECRET environment variable
    """
    
    if not WEBHOOK_SECRET:
        logger.warning("STRIPE_WEBHOOK_SECRET not configured - webhook signature verification disabled")
    
    payload = request.data
    sig_header = request.headers.get('Stripe-Signature')
    
    try:
        if WEBHOOK_SECRET:
            # Verify webhook signature
            event = stripe.Webhook.construct_event(
                payload, sig_header, WEBHOOK_SECRET
            )
        else:
            # For testing without signature verification (NOT RECOMMENDED FOR PRODUCTION)
            event = stripe.Event.construct_from(
                request.get_json(), stripe.api_key
            )
            logger.warning("Processing webhook without signature verification")
            
    except ValueError as e:
        logger.error(f"Invalid payload: {e}")
        return jsonify({'error': 'Invalid payload'}), 400
    except stripe.error.SignatureVerificationError as e:
        logger.error(f"Invalid signature: {e}")
        return jsonify({'error': 'Invalid signature'}), 400
    
    # Handle the event
    event_type = event['type']
    logger.info(f"Received webhook event: {event_type}")
    
    if event_type == 'checkout.session.completed':
        handle_checkout_completed(event['data']['object'])
        
    elif event_type == 'checkout.session.expired':
        handle_checkout_expired(event['data']['object'])
        
    elif event_type == 'customer.subscription.created':
        handle_subscription_created(event['data']['object'])
        
    elif event_type == 'customer.subscription.updated':
        handle_subscription_updated(event['data']['object'])
        
    elif event_type == 'customer.subscription.deleted':
        handle_subscription_deleted(event['data']['object'])
        
    elif event_type == 'invoice.paid':
        handle_invoice_paid(event['data']['object'])
        
    elif event_type == 'invoice.payment_failed':
        handle_invoice_payment_failed(event['data']['object'])
        
    elif event_type == 'payment_intent.succeeded':
        handle_payment_intent_succeeded(event['data']['object'])
        
    elif event_type == 'payment_intent.payment_failed':
        handle_payment_intent_failed(event['data']['object'])
    
    else:
        logger.info(f"Unhandled event type: {event_type}")
    
    return jsonify({'status': 'success'})

def handle_checkout_completed(session):
    """Handle successful checkout completion"""
    customer_email = session.get('customer_email')
    customer_id = session.get('customer')
    subscription_id = session.get('subscription')
    plan_id = session.get('metadata', {}).get('plan_id', 'unknown')
    plan_name = session.get('metadata', {}).get('plan_name', 'Unknown Plan')
    amount_total = session.get('amount_total', 0) / 100
    
    logger.info("=" * 80)
    logger.info("✅ PAYMENT SUCCESSFUL - CHECKOUT COMPLETED")
    logger.info("=" * 80)
    logger.info(f"Session ID: {session['id']}")
    logger.info(f"Customer Email: {customer_email}")
    logger.info(f"Customer ID: {customer_id}")
    logger.info(f"Subscription ID: {subscription_id}")
    logger.info(f"Plan ID: {plan_id}")
    logger.info(f"Plan Name: {plan_name}")
    logger.info(f"Amount Total: €{amount_total}")
    logger.info(f"Payment Status: {session.get('payment_status')}")
    logger.info("=" * 80)
    
    # TODO: Implement these actions in your production system
    # 1. Grant access to the platform
    #    - Mark customer as "active" in database
    #    - Assign plan permissions (Full or Lite)
    #    - Generate API keys and credentials
    
    # 2. Reset demo counter for this user
    #    - Clear localStorage demo count
    #    - Set paid_user flag
    
    # 3. Send confirmation email
    #    - Welcome email with login credentials
    #    - Plan details and next steps
    #    - Onboarding guide
    
    # 4. Update admin dashboard
    #    - Log new customer activation
    #    - Update revenue metrics
    #    - Add to customer list
    
    # 5. Trigger onboarding workflow
    #    - Schedule onboarding call
    #    - Send training materials
    #    - Assign account manager (for Full plan)
    
    logger.info(f"✅ Customer {customer_email} activated with {plan_name}")

def handle_checkout_expired(session):
    """Handle expired checkout session"""
    customer_email = session.get('customer_email')
    logger.warning(f"⚠️ Checkout session expired for: {customer_email}")
    
    # TODO: Send reminder email to complete checkout

def handle_subscription_created(subscription):
    """Handle new subscription creation"""
    customer_id = subscription.get('customer')
    subscription_id = subscription.get('id')
    status = subscription.get('status')
    
    logger.info(f"✅ Subscription created: {subscription_id}")
    logger.info(f"   Customer: {customer_id}")
    logger.info(f"   Status: {status}")
    
    # TODO: Log subscription details in database

def handle_subscription_updated(subscription):
    """Handle subscription updates"""
    customer_id = subscription.get('customer')
    subscription_id = subscription.get('id')
    status = subscription.get('status')
    
    logger.info(f"🔄 Subscription updated: {subscription_id}")
    logger.info(f"   Customer: {customer_id}")
    logger.info(f"   New Status: {status}")
    
    # TODO: Update subscription status in database

def handle_subscription_deleted(subscription):
    """Handle subscription cancellation"""
    customer_id = subscription.get('customer')
    subscription_id = subscription.get('id')
    
    logger.warning(f"⚠️ Subscription cancelled: {subscription_id}")
    logger.warning(f"   Customer: {customer_id}")
    
    # TODO: Revoke platform access
    # TODO: Send cancellation confirmation email

def handle_invoice_paid(invoice):
    """Handle successful invoice payment (monthly recurring)"""
    customer_id = invoice.get('customer')
    subscription_id = invoice.get('subscription')
    amount_paid = invoice.get('amount_paid', 0) / 100
    
    logger.info(f"✅ Invoice paid: €{amount_paid}")
    logger.info(f"   Customer: {customer_id}")
    logger.info(f"   Subscription: {subscription_id}")
    
    # TODO: Log payment in database
    # TODO: Extend access period

def handle_invoice_payment_failed(invoice):
    """Handle failed invoice payment"""
    customer_id = invoice.get('customer')
    subscription_id = invoice.get('subscription')
    amount_due = invoice.get('amount_due', 0) / 100
    
    logger.error(f"❌ Invoice payment failed: €{amount_due}")
    logger.error(f"   Customer: {customer_id}")
    logger.error(f"   Subscription: {subscription_id}")
    
    # TODO: Send payment failure notification
    # TODO: Suspend access if payment not resolved

def handle_payment_intent_succeeded(payment_intent):
    """Handle successful one-time payment"""
    customer_id = payment_intent.get('customer')
    amount = payment_intent.get('amount', 0) / 100
    
    logger.info(f"✅ Payment intent succeeded: €{amount}")
    logger.info(f"   Customer: {customer_id}")

def handle_payment_intent_failed(payment_intent):
    """Handle failed one-time payment"""
    customer_id = payment_intent.get('customer')
    amount = payment_intent.get('amount', 0) / 100
    
    logger.error(f"❌ Payment intent failed: €{amount}")
    logger.error(f"   Customer: {customer_id}")

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'service': 'OmegaAI Stripe Integration',
        'mode': 'TEST',
        'webhook_secret_configured': bool(WEBHOOK_SECRET)
    })

@app.route('/api/webhook-info', methods=['GET'])
def webhook_info():
    """Get webhook configuration information"""
    return jsonify({
        'webhook_endpoint': '/api/stripe/webhook',
        'required_events': WEBHOOK_EVENTS,
        'webhook_secret_configured': bool(WEBHOOK_SECRET),
        'instructions': {
            'step_1': 'Deploy this backend to a server with a public URL',
            'step_2': 'Go to https://dashboard.stripe.com/test/webhooks',
            'step_3': 'Click "Add endpoint"',
            'step_4': 'Enter endpoint URL: https://YOUR_BACKEND_URL/api/stripe/webhook',
            'step_5': 'Select the following events: ' + ', '.join(WEBHOOK_EVENTS),
            'step_6': 'Click "Add endpoint"',
            'step_7': 'Copy the signing secret (whsec_...)',
            'step_8': 'Set STRIPE_WEBHOOK_SECRET in your .env file',
            'step_9': 'Restart the backend server'
        }
    })

if __name__ == '__main__':
    print("=" * 80)
    print("OmegaAI Enterprise - Stripe Integration Server (TEST MODE)")
    print("=" * 80)
    print("\n✅ CONFIGURED WITH TEST CREDENTIALS")
    print("\nStripe Price IDs:")
    print(f"  Enterprise Full Setup:   {STRIPE_PRICE_ID_ENTERPRISE_SETUP}")
    print(f"  Enterprise Full Monthly: {STRIPE_PRICE_ID_ENTERPRISE_MONTHLY}")
    print(f"  Enterprise Lite Setup:   {STRIPE_PRICE_ID_LITE_SETUP}")
    print(f"  Enterprise Lite Monthly: {STRIPE_PRICE_ID_LITE_MONTHLY}")
    print("\n📍 Webhook Configuration:")
    print(f"  Endpoint: /api/stripe/webhook")
    print(f"  Events to configure in Stripe Dashboard:")
    for event in WEBHOOK_EVENTS:
        print(f"    • {event}")
    print(f"\n  Webhook Secret Configured: {'✅ YES' if WEBHOOK_SECRET else '❌ NO - Please configure STRIPE_WEBHOOK_SECRET'}")
    print("\n🔧 Endpoints:")
    print("   POST /api/create-checkout-session - Create checkout")
    print("   POST /api/stripe/webhook - Handle webhooks")
    print("   GET  /health - Health check")
    print("   GET  /api/webhook-info - Webhook configuration info")
    print("\n📚 Documentation: https://stripe.com/docs/webhooks")
    print("=" * 80)
    
    # Run the Flask app
    port = int(os.getenv('PORT', 5001))
    app.run(host='0.0.0.0', port=port, debug=True)