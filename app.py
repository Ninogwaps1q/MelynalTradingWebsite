import os
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, render_template, request, redirect, url_for, session, g, flash
from werkzeug.utils import secure_filename
from datetime import datetime

# --- Configuration ---
app = Flask(__name__)
app.secret_key = 'your_super_secret_key_here' # Change this in production!
DATABASE = 'database.db'
UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Ensure the upload folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# --- Database Helper Functions ---
def get_db():
    """Opens a new database connection if there is none yet for the current application context."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row  # Allows accessing columns by name
    return g.db

@app.teardown_appcontext
def close_connection(exception):
    """Closes the database connection at the end of the request."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    """Initializes the database schema."""
    with app.app_context():
        db = get_db()
        cursor = db.cursor()
        # Users Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS Users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                firstname TEXT NOT NULL,
                lastname TEXT NOT NULL,
                contact TEXT NOT NULL,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'customer' -- 'admin' or 'customer'
            );
        ''')
        # Products Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS Products (
                product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                price REAL NOT NULL,
                stock INTEGER NOT NULL,
                description TEXT,
                image TEXT
            );
        ''')
        # Orders Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS Orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                total_price REAL NOT NULL,
                order_date TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES Users(user_id),
                FOREIGN KEY (product_id) REFERENCES Products(product_id)
            );
        ''')

        # Insert a default Admin user (password: adminpass) if not exists
        try:
            # CORRECT IMPLEMENTATION: HASHING THE PASSWORD
            hashed_password = generate_password_hash('adminpass')
            # FIX: Ensure 7 columns and 7 placeholders are used in the SQL statement
            cursor.execute(
                "INSERT INTO Users (firstname, lastname, contact, username, email, password, role) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ('Nino jay', 'Manabat', '09265827981', 'admin', 'admin@melynal.com', hashed_password, 'admin')
            )
            db.commit()
            print("Default admin user created.")
        except sqlite3.IntegrityError:
            print("Default admin user already exists.")
        
        db.commit()

# --- Auth Decorators ---
def login_required(f):
    """Decorator to ensure user is logged in."""
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    wrapper.__name__ = f.__name__ # Needed for flask routing
    return wrapper

def admin_required(f):
    """Decorator to ensure user is an admin."""
    @login_required
    def wrapper(*args, **kwargs):
        db = get_db()
        user = db.execute('SELECT role FROM Users WHERE user_id = ?', (session['user_id'],)).fetchone()
        if user and user['role'] == 'admin':
            return f(*args, **kwargs)
        flash('Access denied. Admin privileges required.', 'danger')
        return redirect(url_for('index'))
    wrapper.__name__ = f.__name__
    return wrapper

# --- File Upload Helper ---
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# --- Before Request Hook (Context for all templates) ---
@app.before_request
def load_logged_in_user():
    user_id = session.get('user_id')
    g.user = None
    g.is_admin = False
    
    if user_id is not None:
        db = get_db()
        user = db.execute('SELECT * FROM Users WHERE user_id = ?', (user_id,)).fetchone()
        if user:
            g.user = dict(user)
            g.is_admin = (g.user['role'] == 'admin')
            
# --- Core Routes ---

@app.route('/')
def index():
    """Home Page: Lists all products."""
    db = get_db()
    search_query = request.args.get('search', '')
    
    if search_query:
        products = db.execute(
            'SELECT * FROM Products WHERE product_name LIKE ? OR description LIKE ?',
            ('%' + search_query + '%', '%' + search_query + '%')
        ).fetchall()
    else:
        products = db.execute('SELECT * FROM Products ORDER BY product_name').fetchall()
        
    return render_template('index.html', products=products, search_query=search_query)

@app.route('/product/<int:product_id>')
def product_detail(product_id):
    """Product Details Page."""
    db = get_db()
    product = db.execute('SELECT * FROM Products WHERE product_id = ?', (product_id,)).fetchone()
    if product is None:
        flash('Product not found.', 'danger')
        return redirect(url_for('index'))
    return render_template('product_detail.html', product=product)

# --- Authentication Routes ---

@app.route('/register', methods=('GET', 'POST'))
def register():
    """Register/Create New Account."""
    if request.method == 'POST':
        # FIX: Added missing form fields from DB schema
        firstname = request.form.get('firstname', '')
        lastname = request.form.get('lastname', '')
        contact = request.form.get('contact', '')
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        db = get_db()
        error = None

        if not username or not firstname or not lastname or not contact:
            error = 'All personal fields are required.'
        elif not email:
            error = 'Email is required.'
        elif not password:
            error = 'Password is required.'
        
        if error is None:
            try:
                hashed_password = generate_password_hash(password)
                # FIX: Updated SQL to include all user fields
                db.execute(
                    "INSERT INTO Users (firstname, lastname, contact, username, email, password, role) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (firstname, lastname, contact, username, email, hashed_password, 'customer'),
                )
                db.commit()
                flash('Registration successful! Please log in.', 'success')
                return redirect(url_for('login'))
            except sqlite3.IntegrityError:
                error = f"User {username} or email {email} is already registered."

        flash(error, 'danger')

    return render_template('register.html')

@app.route('/login', methods=('GET', 'POST'))
def login():
    """Login functionality."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        error = None
        user = db.execute(
            'SELECT * FROM Users WHERE username = ?', (username,)
        ).fetchone()

        if user is None:
            error = 'Incorrect username.'
        elif not check_password_hash(user['password'], password):
            error = 'Incorrect password.'

        if error is None:
            session.clear()
            session['user_id'] = user['user_id']
            flash('You have successfully logged in.', 'success')
            return redirect(url_for('index'))

        flash(error, 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    """Logout functionality."""
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# --- Customer Features (Cart, Order) ---

@app.route('/cart')
@login_required
def cart():
    """View the shopping cart."""
    cart_items = session.get('cart', {})
    product_ids = cart_items.keys()
    
    products = {}
    total_cart_price = 0
    
    if product_ids:
        db = get_db()
        # Create a placeholder string for the query (?,?,?,...)
        placeholders = ', '.join('?' for _ in product_ids)
        # Fetch products matching the IDs in the cart
        db_products = db.execute(f"SELECT * FROM Products WHERE product_id IN ({placeholders})", list(product_ids)).fetchall()
        
        for product in db_products:
            quantity = cart_items.get(str(product['product_id']), 0)
            if quantity > 0:
                products[product['product_id']] = {
                    'product_id': product['product_id'], # Added ID for update_cart function
                    'name': product['product_name'],
                    'price': product['price'],
                    'quantity': quantity,
                    'subtotal': product['price'] * quantity,
                    'image': product['image']
                }
                total_cart_price += product['price'] * quantity
                
    return render_template('cart.html', cart_products=products, total_cart_price=total_cart_price)

@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
@login_required
def add_to_cart(product_id):
    """Adds a product to the cart session."""
    db = get_db()
    product = db.execute('SELECT stock FROM Products WHERE product_id = ?', (product_id,)).fetchone()
    
    if product is None:
        flash('Product not found.', 'danger')
        return redirect(url_for('index'))

    quantity_str = request.form.get('quantity', '1')
    try:
        quantity = int(quantity_str)
        if quantity < 1:
            quantity = 1
    except ValueError:
        quantity = 1
    
    if product['stock'] < quantity:
        flash(f'Only {product["stock"]} items in stock.', 'danger')
        return redirect(url_for('product_detail', product_id=product_id))

    cart = session.get('cart', {})
    product_id_str = str(product_id)
    current_quantity = cart.get(product_id_str, 0)
    
    # Check if adding this quantity exceeds stock
    if current_quantity + quantity > product['stock']:
        flash(f'Adding {quantity} items exceeds stock. Total in cart would be {current_quantity + quantity}, but only {product["stock"]} available.', 'danger')
    else:
        cart[product_id_str] = current_quantity + quantity
        session['cart'] = cart
        flash('Product added to cart!', 'success')

    # Redirect back to the page where the user came from
    return redirect(request.referrer or url_for('product_detail', product_id=product_id))


@app.route('/update_cart/<int:product_id>', methods=['POST'])
@login_required
def update_cart(product_id):
    """Updates the quantity of a product in the cart."""
    new_quantity = request.form.get('quantity', 0, type=int)
    product_id_str = str(product_id)
    cart = session.get('cart', {})
    
    if product_id_str in cart:
        if new_quantity <= 0:
            del cart[product_id_str]
            flash('Product removed from cart.', 'info')
        else:
            db = get_db()
            product = db.execute('SELECT stock FROM Products WHERE product_id = ?', (product_id,)).fetchone()
            if product and new_quantity <= product['stock']:
                cart[product_id_str] = new_quantity
                flash('Cart updated.', 'success')
            else:
                flash(f'Cannot update. Only {product["stock"]} items in stock.', 'danger')

        session['cart'] = cart
    
    return redirect(url_for('cart'))

@app.route('/checkout')
@login_required
def checkout():
    """Checkout page (simple confirmation)."""
    cart_items = session.get('cart', {})
    if not cart_items:
        flash('Your cart is empty!', 'warning')
        return redirect(url_for('index'))
    
    # Simple display of cart contents for confirmation
    return redirect(url_for('cart')) 
    
@app.route('/place_order', methods=['POST'])
@login_required
def place_order():
    """Processes the order, updates stock, and clears the cart."""
    db = get_db()
    cart_items = session.get('cart', {})
    user_id = session['user_id']
    order_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    if not cart_items:
        flash('Your cart is empty. Cannot place an order.', 'warning')
        return redirect(url_for('index'))

    try:
        # Loop through cart and create orders, update stock
        for product_id_str, quantity in cart_items.items():
            product_id = int(product_id_str)
            product = db.execute('SELECT price, stock FROM Products WHERE product_id = ?', (product_id,)).fetchone()
            
            if product is None or product['stock'] < quantity:
                flash(f"Order failed: Insufficient stock for product ID {product_id}. Please check your cart.", 'danger')
                db.rollback()
                return redirect(url_for('cart'))
                
            total_price = product['price'] * quantity
            
            # 1. Record the order
            db.execute(
                'INSERT INTO Orders (user_id, product_id, quantity, total_price, order_date) VALUES (?, ?, ?, ?, ?)',
                (user_id, product_id, quantity, total_price, order_date)
            )
            
            # 2. Update stock
            new_stock = product['stock'] - quantity
            db.execute(
                'UPDATE Products SET stock = ? WHERE product_id = ?',
                (new_stock, product_id)
            )
            
        db.commit()
        session.pop('cart', None) # Clear the cart
        flash('Order placed successfully! Thank you for shopping with Melynal Trading.', 'success')
        return redirect(url_for('order_history'))
        
    except Exception as e:
        db.rollback()
        flash(f"An error occurred while placing the order: {e}", 'danger')
        return redirect(url_for('cart'))

@app.route('/order_history')
@login_required
def order_history():
    """Displays the user's past orders."""
    db = get_db()
    orders = db.execute(
        '''SELECT o.*, p.product_name, p.image 
           FROM Orders o JOIN Products p ON o.product_id = p.product_id 
           WHERE o.user_id = ? 
           ORDER BY o.order_date DESC''',
        (session['user_id'],)
    ).fetchall()
    
    return render_template('order_history.html', orders=orders)


# --- Admin Features ---

@app.route('/admin')
@admin_required
def admin_dashboard():
    """Admin Dashboard: Lists products and provides links for management."""
    db = get_db()
    products = db.execute('SELECT * FROM Products ORDER BY product_name').fetchall()
    
    return render_template('admin/dashboard.html', products=products)

@app.route('/admin/add_product', methods=('GET', 'POST'))
@admin_required
def add_product():
    """Admin: Add New Product."""
    if request.method == 'POST':
        name = request.form['product_name']
        price = request.form['price']
        stock = request.form['stock']
        description = request.form['description']
        image_file = request.files['image']
        db = get_db()
        error = None
        
        if not name or not price or not stock:
            error = 'Name, price, and stock are required.'
        
        # File upload handling
        filename = 'default.jpg' # Default image if none uploaded or invalid
        if image_file and allowed_file(image_file.filename):
            filename = secure_filename(image_file.filename)
            # Prepend a timestamp to avoid name collisions
            filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        elif image_file and image_file.filename != '':
             error = 'Invalid image file type. Allowed: png, jpg, jpeg, gif.'

        if error is None:
            try:
                db.execute(
                    "INSERT INTO Products (product_name, price, stock, description, image) VALUES (?, ?, ?, ?, ?)",
                    (name, float(price), int(stock), description, filename),
                )
                db.commit()
                flash(f'Product "{name}" added successfully.', 'success')
                return redirect(url_for('admin_dashboard'))
            except Exception as e:
                error = f'Database error: {e}'

        flash(error, 'danger')

    return render_template('admin/add_product.html')

@app.route('/admin/edit_product/<int:product_id>', methods=('GET', 'POST'))
@admin_required
def edit_product(product_id):
    """Admin: Update Product Details."""
    db = get_db()
    product = db.execute('SELECT * FROM Products WHERE product_id = ?', (product_id,)).fetchone()
    
    if product is None:
        flash('Product not found.', 'danger')
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        name = request.form['product_name']
        price = request.form['price']
        stock = request.form['stock']
        description = request.form['description']
        image_file = request.files['image']
        error = None
        current_image = product['image']
        
        if not name or not price or not stock:
            error = 'Name, price, and stock are required.'
            
        # Handle new image upload
        if image_file and allowed_file(image_file.filename):
            # Delete old image if it's not the default and not being reused
            if current_image and current_image != 'default.jpg':
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], current_image))
                except OSError:
                    pass # Ignore if file not found
            
            filename = secure_filename(image_file.filename)
            filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            current_image = filename
        elif image_file.filename != '':
            error = 'Invalid image file type. Allowed: png, jpg, jpeg, gif.'
        
        if error is None:
            try:
                db.execute(
                    "UPDATE Products SET product_name=?, price=?, stock=?, description=?, image=? WHERE product_id=?",
                    (name, float(price), int(stock), description, current_image, product_id),
                )
                db.commit()
                flash(f'Product "{name}" updated successfully.', 'success')
                return redirect(url_for('admin_dashboard'))
            except Exception as e:
                error = f'Database error: {e}'

        flash(error, 'danger')
        
    return render_template('admin/edit_product.html', product=product)

@app.route('/admin/delete_product/<int:product_id>', methods=('POST',))
@admin_required
def delete_product(product_id):
    """Admin: Delete Product."""
    db = get_db()
    product = db.execute('SELECT image, product_name FROM Products WHERE product_id = ?', (product_id,)).fetchone()
    
    if product is None:
        flash('Product not found.', 'danger')
        return redirect(url_for('admin_dashboard'))

    try:
        # Delete product from DB
        db.execute('DELETE FROM Products WHERE product_id = ?', (product_id,))
        # Check and delete the associated image file
        image_filename = product['image']
        if image_filename and image_filename != 'default.jpg':
            try:
                os.remove(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))
            except OSError:
                pass # Ignore if file not found
        
        db.commit()
        flash(f'Product "{product["product_name"]}" and associated data deleted.', 'success')
    except Exception as e:
        db.rollback()
        flash(f'Error deleting product: {e}. Check if there are related orders.', 'danger')

    return redirect(url_for('admin_dashboard'))

@app.route('/admin/orders')
@admin_required
def view_all_orders():
    """Admin: View all orders."""
    db = get_db()
    # Fetch all orders with user and product details
    orders = db.execute(
        '''SELECT o.order_id, o.quantity, o.total_price, o.order_date,
                  u.username, u.email,
                  p.product_name
           FROM Orders o
           JOIN Users u ON o.user_id = u.user_id
           JOIN Products p ON o.product_id = p.product_id
           ORDER BY o.order_date DESC'''
    ).fetchall()
    
    return render_template('admin/all_orders.html', orders=orders)


if __name__ == '__main__':
    # Initialize the database and create tables/admin user on first run
    init_db() 
    app.run(debug=True)