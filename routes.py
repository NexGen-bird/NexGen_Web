from flask import render_template, request, redirect, url_for, flash, session, jsonify, render_template_string
from app import app, db
import os
from werkzeug.utils import secure_filename
from models import User, Customer, Transaction, Investment, Locker
from forms import LoginForm, ForgotPasswordForm, AdmissionForm, TransactionForm
from utils import create_whatsapp_url, get_whatsapp_receipt_message,get_receipt_link_msg, get_whatsapp_expiry_reminder, calculate_age, format_currency, format_currency_denomination
from datetime import datetime, date, timedelta
from sqlalchemy import func, extract
import json
import threading
import concurrent.futures
from functools import partial
from utilities.supabase_db import *
from utilities.apputils import *

from supabase_lib.supabase_auth import *

app.jinja_env.filters["bgcolor"] = get_background_color
def is_login_valid():
    Check_Customer = """
    SELECT * FROM "Customers"
    """
    check = run_sql(Check_Customer)
    return check
@app.route('/')
def index():
    if not is_login_valid():
        return redirect(url_for('login'))
    return redirect(url_for('customers'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        # user = User.query.filter_by(email=form.email.data).first()
        user = login_with_email_password(form.email.data,form.password.data)
        print(f"User details--> {user}")
        # if user and user.check_password(form.password.data):
        if user:
            session['user_id'] = user.user.id
            session['email'] = user.user.email
            # session["access_token"] = user.session.access_token
            # session["refresh_token"] = user.session.refresh_token
            session['userName'] = "Abhijit Shinde" if "shinde" in user.user.email else "Jayesh Thakre" if "thakre" in user.user.email else "NexGen" 
            # print("Response ----> ",user,"------>End<-------")
            # flash('Logged in successfully!', 'success')
            
            # flash(session.get("email"),'success')
            return redirect(url_for('customers'))
        # else:
        #     flash('Invalid email or password.', 'danger')
    return render_template('login.html', form=form)

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user:
            # In a real application, you would send an email here
            flash('Password reset link sent to your email!', 'info')
        else:
            flash('No account found with that email address.', 'warning')
        return redirect(url_for('login'))
    return render_template('forgot_password.html', form=form)

@app.route('/logout')
def logoutuser():
    session.pop('user_id', None)
    # flash('Logged out successfully!', 'info')
    session.pop('admission_form_details', None)
    session.pop('transaction_type', None)
    logout()
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    
    if not is_login_valid():
        return redirect(url_for('login'))
    
    api_results = {}
    shifts = {"morning": "45", "afternoon": "45", "evening": "45","night":"45","weekend":"20"}

    weekend_ppl_count = """
                        SELECT 20-COUNT(DISTINCT customerid) as count
                        FROM subscription
                        WHERE isactive = 1 and planstartdate <= current_date and planduerationid = 6
                        """
    shiftwiseactivecount = """
                            SELECT CONCAT('Shift',shiftid, ':', 45-COUNT(DISTINCT seatid)) as count
                            FROM subscription
                            WHERE isactive = 1 and planstartdate <= current_date and planduerationid != 6-- Filter for active subscriptions
                            GROUP BY shiftid
                            """
    collection_query = """SELECT 
SUM(CASE WHEN transaction_type = 'IN' THEN amount ELSE 0 END) AS total_revenue,
SUM(CASE WHEN transaction_type = 'OUT' THEN amount ELSE 0 END) AS total_expenses
    FROM "Transactions"
    """
    active_members_query = """select count(distinct customerid)
                            from subscription
                            where isactive=1
                            """
    exp_members_query = """SELECT DISTINCT ON (c.id) 
                                c.id, 
                                c.name,
                                c.phone_number, 
                                p.planstartdate,
                                p.planexpirydate,
                                c.profile_image,
                                c.address,
                                (select plandueration from plandueration where id in(p.planduerationid)) as "plan"
                            FROM "Customers" c
                            INNER JOIN "subscription"  p ON c.id = p.customerid
                            where p.planexpirydate >= current_date
                            """
    expired_count = """
                    select count(distinct customerid)
                    from subscription
                    where isactive=0 and customerid not in (select distinct customerid
                    from subscription
                    where isactive=1)
                    """
    month_start,month_end = apputils.get_current_period_range()
    print("This is dates ---> ",month_start,month_end)
    api_tasks = {
        "shiftcount": partial(run_sql,shiftwiseactivecount),
        "weekendcount": partial(run_sql,weekend_ppl_count),
        "collection": partial(run_sql,collection_query),
        "active_members": partial(run_sql,active_members_query),
        "pnl_amount": partial(get_net_profit,month_start,month_end),
        "expired_count": partial(run_sql,expired_count),
        "expiring_members": partial(run_sql,exp_members_query),
        "monthly_cash_upi":partial(get_monthly_cash_upi,month_start,month_end), # change back to normal function while deplyment (create normal function in Supabase)
    }

    results = {}
    #login_with_email_password("abhijit.shinde@test.com","india@123")
    # with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
    #     future_to_key = {
    #         executor.submit(func): key for key, func in api_tasks.items()
    #     }

    #     for future in concurrent.futures.as_completed(future_to_key):
    #         key = future_to_key[future]
    #         try:
    #             results[key] = future.result()
    #         except Exception as e:
    #             results[key] = f"Error: {str(e)}"

    # New Logic ------
    for key, func in api_tasks.items():
        try:
            results[key] = func()
        except Exception as e:
            results[key] = f"Error: {str(e)}"
    api_results = results
    # Schedule UI update only if still active
    if api_results:
        _active_members = api_results['active_members']
        shiftcount = api_results['shiftcount']
        weekendcount = api_results['weekendcount']
        collection = api_results['collection']
        pnl_amount = api_results['pnl_amount']
        _expired_count = api_results['expired_count']
        expiring_members = api_results['expiring_members'] 
        monthly_cash_upi = api_results['monthly_cash_upi']
        
        if monthly_cash_upi != None:
            payment_classification = " + ".join(f"{item['payment_method_type']}: {item['net_profit']}" for item in monthly_cash_upi)
        else:
            payment_classification = ("Cash: 0 + UPI: 0")
        dash_active_members = str("0" if _active_members[0]['count']==None else _active_members[0]['count'])
        
        dash_pnl_amount = str(0 if pnl_amount==None else apputils.format_number(float(pnl_amount)))
        dash_pnl_amount_absolute = str("{} {} ({})".format("₹",format_inr(0 if pnl_amount==None else pnl_amount),payment_classification))
        # dash_monthly_cash_upi = str("{} {}".format("₹",format_inr(0 if pnl_amount==None else monthly_cash_upi)))
        
        if weekendcount:# weekend batch available seats
            print("Weekend batch --> ",weekendcount[0]['count'])
            shifts["weekend"] = str(weekendcount[0]['count'])
        
        # Set Shift count details
        
        if shiftcount:# 1st, 2nd, 3rd, 4th shift availble seats
            # Mapping shift names to dictionary keys
            shift_mapping = {
                "Shift1": "morning",
                "Shift2": "afternoon",
                "Shift3": "evening",
                "Shift4": "night"
            }

            # Update shifts from shiftcount
            for x in shiftcount:
                shift, count = x['count'].split(":")
                if shift in shift_mapping:
                    shifts[shift_mapping[shift]] = count
        
        if collection:
            dash_collection_amount = str("0" if collection[0]['total_revenue']==None else "{}{}".format("₹", format_number(float(collection[0]["total_revenue"]))))
            dash_collection_amount_absolute = str("0" if collection[0]['total_revenue']==None else "{} {}".format("₹", format_inr(collection[0]["total_revenue"])))
            dash_expense_amount = str("0" if collection[0]['total_expenses']==None else "{}{}".format("₹",format_number(float(collection[0]["total_expenses"]))))
            dash_expense_amount_absolute = str("0" if collection[0]['total_expenses']==None else "{} {}".format("₹",format_inr(collection[0]["total_expenses"])))
            dash_net_pnl ="{}{}".format("₹", format_number(float(int(0 if collection[0]['total_revenue']==None else collection[0]['total_revenue']) - int(0 if collection[0]['total_expenses']==None else collection[0]['total_expenses']))))        
            dash_net_pnl_absolute ="{} {}".format("₹", format_inr(int(0 if collection[0]['total_revenue']==None else collection[0]['total_revenue']) - int(0 if collection[0]['total_expenses']==None else collection[0]['total_expenses'])))      

        dash_expired_count = str("0" if _expired_count[0]['count']==None else _expired_count[0]['count'])     

        if expiring_members:
            sorted_expiring_subscriptions_data = sorted(expiring_members, key=lambda x: datetime.strptime(x['planexpirydate'], "%Y-%m-%d"), reverse=False)
            # for x in sorted_data:
                # self.expCard(id=x['id'],name=x['name'],expdate=x['planexpirydate'],phone=x['phone_number'],img=x['profile_image'])
        else:
            print("No Expiring subciptions..")
    # -------------->OLD SECTION<----------------
    # Calculate dashboard metrics

    # Available lockers
    query = """
select distinct customerid FROM subscription where islocker != 0 and isactive = 1

"""
    locker_occupied_by = run_sql(query=query)
    if locker_occupied_by != None:
        occupied_lockers = len(locker_occupied_by)
    else:
        occupied_lockers = 0
        
    total_lockers = 6  # Total number of lockers
    available_lockers = total_lockers - occupied_lockers
    
    metrics = {
        'active_members': dash_active_members,
        'expired_subscriptions': dash_expired_count,
        'current_month_pl': dash_pnl_amount,
        'net_pl': dash_net_pnl,
        'total_collection': dash_collection_amount,
        'total_expenses': dash_expense_amount,
        'dash_collection_amount_absolute': dash_collection_amount_absolute,
        'dash_expense_amount_absolute':dash_expense_amount_absolute,
        'dash_net_pnl_absolute': dash_net_pnl_absolute,
        'dash_pnl_amount_absolute': dash_pnl_amount_absolute
    }
    
    return render_template('dashboard.html', 
                         metrics=metrics, 
                         shifts=shifts,
                         available_lockers=available_lockers,
                         expiring_subscriptions=sorted_expiring_subscriptions_data,
                         create_whatsapp_url=create_whatsapp_url,
                         get_whatsapp_expiry_reminder=get_whatsapp_expiry_reminder)

@app.route("/api/customer/<customer_id>")
def get_customer(customer_id):
    # just dummy data for testing
    print("This is customer data --> ",customer_id)
    customer_info = f"""
SELECT *
FROM (
    SELECT
        c.id,
        c.name,
        c.phone_number,
        c.email,
        p.planstartdate,
        p.planexpirydate,
        c.profile_image,
        c.address,
        c.dob,
        c.education,
        (SELECT plandueration 
         FROM plandueration 
         WHERE id = p.planduerationid) AS "plan",
        ROW_NUMBER() OVER (
            PARTITION BY c.id
            ORDER BY p.planexpirydate DESC
        ) AS rn
    FROM "Customers" c
    JOIN "subscription" p 
      ON c.id = p.customerid
    WHERE c.id = '{customer_id}'
) t
WHERE rn = 1

"""
    cust_data = run_sql(customer_info)
    print("This is data -- > ",cust_data)
    if cust_data:
        customer_data = {
            "id": cust_data[0]['id'],
            "name": cust_data[0]['name'],
            "phone_number": cust_data[0]['phone_number'],
            "email": cust_data[0]['email'],
            "plan": f"Premium {cust_data[0]['plan']}",
            "planexpirydate": date_format(cust_data[0]['planexpirydate']),
            "address": cust_data[0]['address'],
            "dob": cust_data[0]['dob'],
            "education": cust_data[0]['education'],
            # "profile_image": "/static/images/male.jpg"
            "profile_image": cust_data[0]['profile_image'].replace('assets/img', '/static/images') if 'assets' in cust_data[0]['profile_image'] else cust_data[0]['profile_image']
        }
    else:
        customer_data= {}
    return jsonify(customer_data)

# Profile image upload 
@app.route('/upload-profile', methods=['POST'])
def upload_profile():
    
    image_file = request.files.get('profile_image')
    user_id = request.form.get('user_id')
    phone_number = request.form.get('phone_number')
    print("User_id --> ", user_id)
    print("image_file --> ", image_file)

    if not image_file or not user_id:
        return jsonify({"success": False}), 400

    import os, uuid

    os.makedirs("temp_images", exist_ok=True)

    image_filename = f"{uuid.uuid4()}.jpg"
    temp_image_path = os.path.join("temp_images", image_filename)

    # Save temporarily
    image_file.save(temp_image_path)
    try:
        print("temp file path --> ",temp_image_path)
        print("temp file path --> ",image_file)
        print("Phone Number --> ",phone_number)
    #     # image_filename = admission_form_data['customer_profile_image']
        temp_image_path = (
            os.path.join("temp_images", image_filename)
            if image_filename else None
        )
        # user_details = get_customers_details("id",admission_form_data['customer_phone_number'])
        # user_id = user_details[0]['id']
        if temp_image_path and os.path.exists(temp_image_path):
            upload_image(temp_image_path,str(user_id))
            profile_url = get_profile_img(user_id)
            update_customer(phone_number,{"profile_image":f"{profile_url}"})
            # Delete Temp file stored
            os.remove(temp_image_path)
        else:
            print("image File is not exist in temp folder..")
        # # Upload to Supabase
        # upload_image(temp_image_path, str(user_id))

    #     # Get new URL
        profile_url = get_profile_img(user_id)

    #     # Remove temp file
    #     os.remove(temp_image_path)

        return jsonify({
            "success": True,
            "new_url": profile_url
        })

    except Exception as e:
        print("Upload error:", e)
        return jsonify({"success": False}), 500

@app.route("/autocomplete/txnnames")
def autocomplete_txnnames():
    # Fetch all names once
    customer_data = run_sql("""SELECT name,phone_number 
                            FROM "Customers"
                            """)
    names = customer_data  # should return a list like ["Alice", "Bob", "Charlie"]
    # print(names)
    print(customer_data)
    if names:
        q = request.args.get("q", "").strip().lower()
        results = []

        if q:
            # Filter names containing query (case-insensitive)
            results = [f"{name['name']} - {name['phone_number']}" for name in names if q in name['name'].lower()]
            print(f"Serch--> {results}")
        # Limit to 10 results
        results = results[:10]
    else:
        flash("No Contacts details found..","danger")
        results = None
    return jsonify(results)

@app.route("/autocomplete/names")
def autocomplete_names():
    # Fetch all names once
    names = get_all_customers_names()  # should return a list like ["Alice", "Bob", "Charlie"]
    if names:
        q = request.args.get("q", "").strip().lower()
        results = []

        if q:
            # Filter names containing query (case-insensitive)
            results = [name for name in names if q in name.lower()]
        # Limit to 10 results
        results = results[:10]
    else:
        flash("No Contacts details found..","danger")
        results = None
    return jsonify(results)

@app.route("/autocomplete/contacts")
def autocomplete_contacts():
    # Fetch all names once
    names = get_all_customers_contact()  # should return a list like ["9930253216", "1234567890", "9087654321"]
    if names:
        q = request.args.get("q", "").strip()
        results = []

        if q:
            # Filter names containing query (case-insensitive)
            results = [name for name in names if q in name]
        # Limit to 10 results
        results = results[:10]
    else:
        flash("No Contacts details found..","danger")
        results = None
    return jsonify(results)


@app.route("/get_student_details", methods=["GET"])
def get_student_details():
    # get_customers_details("name",text_item)
    contact = request.args.get("contact")
    name = request.args.get("name")
    details = None

    if contact:
        result = get_customers_details("phone_number",contact)
        if result:
            details = result[0]
        else:
            flash("Please Re-Login")
            
    elif name:
        result = get_customers_details("name",name)
        if result:
            details = result[0]
        else:
            flash("Please Re-Login")

    # Placeholder response (replace with Supabase DB call)
    if details:
        
        return {
            "full_name": details["name"],
            "contact_number": details["phone_number"],
            "dob": details["dob"],
            "gender": details["gender"],
            "email": details["email"],
            "study_option": details["joining_for"],
            "education_details": details["education"],
            "address": details["address"],
            # "profile_img":details["profile_image"]
            "profile_img":details["profile_image"].replace('assets/img', '/static/images') if 'assets' in details["profile_image"] else details["profile_image"]
            
        }
    return {}
@app.route("/redirect_transaction")
def redirect_transaction():
    customer_id = request.args.get('customer_id')
    result = get_customers_details("id",customer_id)
    if result:
        details = result[0]
            
        form_data = {
                    "customer_name": details["name"],
                    "customer_dob": details["dob"],
                    "customer_gender": details["gender"],
                    "customer_phone_number": details["phone_number"],
                    "customer_email": details["email"],
                    "customer_education": details["education"],
                    "customer_joining_for": details["joining_for"],
                    "customer_address": details["address"],
                    "customer_profile_image": "assets/img/female.jpg" if details["gender"] == "Female" else "assets/img/male.jpg",
                    # "customer_profile_image": self.profile_image.strip(),
                }
            # print("Form Data - > ",form_data)
        session['admission_form_details'] = form_data
    else:
        print("No details present")
    return redirect(url_for('add_transaction', customer_details=None, transaction_type='Admission'))

@app.route('/admission', methods=['GET', 'POST'])
def admission():
    #login_with_email_password("abhijit.shinde@test.com","india@123")

    if not is_login_valid():
        return redirect(url_for('login'))
    
    form = AdmissionForm()
    if form.validate_on_submit():
        print("Admission form submission method...")
        age = calculate_age(form.date_of_birth.data)
        image_file = form.student_image.data
        image_filename = None

        if image_file:
            import os, uuid

            os.makedirs("temp_images", exist_ok=True)

            image_filename = f"{uuid.uuid4()}.jpg"
            temp_image_path = os.path.join("temp_images", image_filename)

            image_file.save(temp_image_path)

        form_data = {
                "customer_name": form.full_name.data,
                "customer_dob": form.date_of_birth.data.strftime('%Y-%m-%d'),
                "customer_gender": form.gender.data,
                "customer_phone_number": form.contact_number.data,
                "customer_email": form.email.data,
                "customer_education": form.education_details.data,
                "customer_joining_for": form.study_option.data,
                "customer_address": form.address.data,
                # "customer_profile_image": "assets/img/female.jpg" if form.gender.data == "Female" else "assets/img/male.jpg",
                "customer_profile_image": ("assets/img/female.jpg" if form.gender.data == "Female" else "assets/img/male.jpg") if image_filename == None else image_filename,
            }
        # print("Form Data - > ",form_data)
        session['admission_form_details'] = form_data
        # flash(form_data,'success')
        
        flash('Admission form submitted successfully!', 'success')
        return redirect(url_for('add_transaction', customer_details=None, transaction_type='Admission'))
    
    return render_template('admission.html', form=form)

@app.route('/add-transaction', methods=["GET", "POST"])
@app.route('/add-transaction/<customer_details>', methods=["GET", "POST"])
def add_transaction(customer_details=None):
    # login_with_email_password("abhijit.shinde@test.com","india@123")
    # flash(f"Session data --> {session.get('admission_form_details')}",'success')
    if not is_login_valid():
        return redirect(url_for('login'))
    customer_details = session.get('admission_form_details')
    number = "918108236131"
    form = TransactionForm()
    customers = (run_sql(f"""SELECT name,phone_number From "Customers" """))
    
    # If coming from admission page, pre-select customer and transaction type
    selected_customer = None
    if customer_details:
        selected_customer_query = run_sql(f"""SELECT name,phone_number From "Customers" where phone_number = '{customer_details['customer_phone_number']}'""")
        selected_customer = {'name':customer_details['customer_name'],'phone_number':customer_details['customer_phone_number']} if selected_customer_query == None else selected_customer_query[0]
        # print("Test -->",selected_customer)
        form.transaction_type.data = request.args.get('transaction_type', 'Admission')
        form.description.data ='admission'
        form.txn_made_by.data =customer_details['customer_name']
        form.txn_made_to.data = session.get('userName').lower()
    
    if form.validate_on_submit():
        txn_date = apputils.add_current_time_to_date(form.transaction_date.data.strftime('%Y-%m-%d'))
        # data for admission SP
        plantypeid = 1
        if len(form.shifts.data) >3:
            plantypeid = 5
        elif len(form.shifts.data) >2:
            plantypeid = 3
        elif len(form.shifts.data) ==2:
            plantypeid = 2
        else:
            plantypeid = 1
        admission_form_data = {
                "customer_name": "",
                "customer_dob": "2000-09-28",
                "customer_gender": f"",
                "customer_phone_number": "",
                "customer_email": "",
                "customer_education": "",
                "customer_joining_for": "",
                "customer_address": "",
                "customer_profile_image": "assets/img/female.jpg" 
                # "customer_profile_image": self.profile_image.strip(),
            }
        data = {
            "customer_transaction_date": txn_date,
            "customer_transaction_type": form.txn_type.data,
            "customer_amount": form.amount.data or 0,
            "customer_amount_upi": form.upi_amount.data or 0,
            "customer_amount_cash": form.cash_amount.data or 0,
            "customer_payment_method": form.payment_method.data,
            "customer_description": form.description.data.strip(),
            "customer_transaction_for": form.transaction_type.data.strip(),
            "customer_transaction_made_to": form.txn_made_to.data.strip(),
            "customer_plantypeid": plantypeid,
            "customer_planduerationid": form.plan.data,
            "customer_shiftid": form.shifts.data,  # Pass multiple shift IDs as a list
            "customer_seatid": 1,
            "customer_planstartdate": form.start_date.data.strftime('%Y-%m-%d'),
            "customer_planexpirydate":form.end_date.data.strftime('%Y-%m-%d'),
            "customer_paymenttype": form.payment_method.data,
            "customer_isactive": 1,
            "is_locker": 1 if form.locker_number.data>0 else 0,
            "locker_no": int(form.locker_number.data)
        }
        # flash(f"Transaction form data --> {data}","danger")
        # in case user directly add renewal from Add TXN page by selecting customer name
        if not customer_details and form.transaction_type.data == "Admission":
            # flash(f"customer details --> {customer_details} and {form.transaction_type.data}")
            admission_form_data.update({"customer_phone_number":(request.form.get('full_name').split("-")[1]).strip()})
            # flash(f"selected data ---> {admission_form_data}")
        if form.transaction_type.data != "Admission":
            try:
                res = create_transaction(txn_date=txn_date,
                                transaction_type=form.txn_type.data,
                                amount=int(form.amount.data or 0),
                                amount_upi=int(form.upi_amount.data or 0),
                                amount_cash=int(form.cash_amount.data or 0),
                                txn_made_by=(form.txn_made_by.data.lower()).strip(),
                                payment_method=form.payment_method.data,
                                transaction_for=form.transaction_type.data,
                                description=form.description.data.strip(),
                                transaction_made_to= (form.txn_made_to.data.lower()).strip())
                # flash(f"Txn Response --> {res}", 'danger')
                result = res.split(":")[0]
                if result.strip()=="Pass":
                    apputils.snack(color="green",msg="Transaction Submitted Successfully!")
                    session.pop('admission_form_details', None)
                    session.pop('transaction_type', None)
                    try:
                        msg = f"""
        *ENTRY FROM WEBSIDE*
        Transaction Type - OUT/Expense
        Transaction Date - {txn_date}
        Transaction Made By - {(form.txn_made_by.data.lower())}
        Transaction Made To - {(form.txn_made_to.data.lower())}
        Amount - {form.amount.data}
        Mode of Transaction - {form.payment_method.data}
        Description - {form.description.data.strip()}

        """
                        print(msg)
                        # create_whatsapp_url(phone_number=number,message=msg)
                        return jsonify({
                            "status": "success",
                            "phone": number,
                            "message": msg
                    })
                    except Exception as e:
                            apputils.snack("red",f"{e}")
            except Exception as e:
                apputils.snack("red",f"{e}")
        else:
            if customer_details:
                admission_form_data.update(customer_details)
            admission_form_data.update(data)
            # flash(f"Admission Form --> {admission_form_data}")
            # res = insert_addmissionqa(admission_form_data)
            res = insert_addmission(admission_form_data)
            # print(f"Admission Result --> {res}")
            result = res.split(":")[0] if res != None else "Fail : Unknown"
            if result.strip()=="Pass":
                apputils.snack(color="green",msg="Admission Submitted Successfully!")
                session.pop('admission_form_details', None)
                session.pop('transaction_type', None)
                try:
                    image_filename = admission_form_data['customer_profile_image']
                    print("#############image file name --->", image_filename)
                    temp_image_path = (
                        os.path.join("temp_images", image_filename)
                        if image_filename else None
                    )
                    # print("################# temp_image_path --> ", temp_image_path)
                    user_details = get_customers_details("phone_number",admission_form_data['customer_phone_number'])
                    # print("################# user_details --> ", user_details)
                    user_id = user_details[0]['id']
                    # print("#################User id --> ", user_id)
                    if temp_image_path and os.path.exists(temp_image_path):
                        upload_image(temp_image_path,str(user_id))
                        profile_url = get_profile_img(user_id)
                        update_customer(admission_form_data['customer_phone_number'],{"profile_image":f"{profile_url}"})
                        # Delete Temp file stored
                        os.remove(temp_image_path)
                    else:
                        print("image File is not exist in temp folder..")
                    print(f"shifts --> {form.shifts.data}")
                    receipt_data = {
                        "customer_name": str(admission_form_data['customer_name']) if admission_form_data['customer_name']!="" else (request.form.get('full_name').split("-")[0]).strip(),
                        "customer_phone_number": str(admission_form_data['customer_phone_number']),

                        "customer_transaction_date": txn_date,
                        "customer_transaction_id": int((res.split(":")[2]).strip()),
                        "customer_receiptid": str((res.split(":")[4]).strip()),
                        "customer_payment_method": str(form.payment_method.data),
                        "customer_amount": int(form.amount.data),

                        "customer_planstartdate": form.start_date.data.strftime('%Y-%m-%d'),
                        "customer_planexpirydate": form.end_date.data.strftime('%Y-%m-%d'),
                        "customer_shift": str(apputils.get_shift_text(form.shifts.data)),
                        "customer_plantype": str(get_plan_from_id(form.plan.data))
                    }
                    # flash(f"receipt data --> {receipt_data}")
                    receipt_res = insert_receipt_data(receipt_data)
                    # receipt_res = insert_receipt_dataqa(receipt_data)
                    # print(f"receipt Result --> {receipt_res}")
                    if receipt_res:
                        receipt_result = receipt_res.split(":")[0]
                        if receipt_result.strip()=="Pass":
                            apputils.snack(color="green",msg=receipt_res.split(":")[1])
                        else:
                            apputils.snack(color="red",msg=receipt_res.split(":")[1])
                    else:
                        flash("No Receipt result")
                    msg_ = f"""
    *ENTRY FROM WEBSIDE*
    ID - NG
    Name - {receipt_data['customer_name']}
    phone - {receipt_data['customer_phone_number']}
    Shift - {receipt_data['customer_shift']}
    Locker Number - {admission_form_data['locker_no'] if admission_form_data['is_locker']==1 else "No Locker Taken"}
    Payment mode - {receipt_data['customer_payment_method']}
    Payment Amount- {receipt_data['customer_amount']}
    Payment date - {date_format(txn_date)}
    Joining Date - {date_format(receipt_data['customer_planstartdate'])}
    Subscription Expiry date - {date_format(receipt_data['customer_planexpirydate'])}
                    """ 
                    # create_whatsapp_url(phone_number=number,message=msg)
                except Exception as e:
                        apputils.snack("red",f"in receipt error --> {e}")
            else:
                apputils.snack(color="red",msg=str(res))
            print(msg_)
            return jsonify({
                    "status": "success",
                    "phone": number,
                    "message": msg_ if msg_ else "Something went wrong"
                })
        # return redirect(url_for('transactions'))
    else:# Clear Session
        print("Form errors:", form.errors)
        # flash("outside Validate Method", "danger")
        # session.pop('admission_form_details', None)
        # session.pop('transaction_type', None)
    
    return render_template('add_transaction.html', 
                         form=form, 
                         customers=customers, 
                         selected_customer=selected_customer)

# @app.route('/redirect-whatsapp')
# def redirect_whatsapp():
#     phone = request.args.get("phone")
#     message = request.args.get("message")
#     return create_whatsapp_url(phone_number=phone, message=message)

@app.route('/transactions')
def transactions():
    if not is_login_valid():
        return redirect(url_for('login'))
    #login_with_email_password("abhijit.shinde@test.com","india@123")
    
    # page = request.args.get('page', 1, type=int)
    transactions = get_transactionspagedata()
    # print("This is Test -->", transactions)
    # .paginate(
    #     page=page, per_page=20, error_out=False
    # )
    # Simple pagination implementation
    # per_page = 20
    # total = len(transactions)
    # start = (page - 1) * per_page
    # end = start + per_page
    # items = transactions[start:end]
    
    # Create pagination object manually
    # class Pagination:
    #     def __init__(self, page, per_page, total, items):
    #         self.page = page
    #         self.per_page = per_page
    #         self.total = total
    #         self.items = items
    #         self.pages = (total + per_page - 1) // per_page
    #         self.has_prev = page > 1
    #         self.has_next = page < self.pages
    #         self.prev_num = page - 1 if self.has_prev else None
    #         self.next_num = page + 1 if self.has_next else None
            
    #     def iter_pages(self, left_edge=2, right_edge=2, left_current=2, right_current=3):
    #         last = self.pages
    #         for num in range(1, last + 1):
    #             if num <= left_edge or \
    #                (self.page - left_current - 1 < num < self.page + right_current) or \
    #                num > last - right_edge:
    #                 yield num
    
    # transactions_with_pages = Pagination(page, per_page, total, items)
    return render_template('transactions.html', transactions=transactions,
                           create_whatsapp_url=create_whatsapp_url,
                           get_receipt_link_msg=get_receipt_link_msg)

@app.template_filter("format_date")
def date_format_to(date_):
    return date_format(date_)

@app.template_filter("format_inr")
def format_to_inr(value):
    return format_inr(value if value else 0)

@app.route('/customers')
def customers():
    try:
        if not is_login_valid():
            return redirect(url_for('login'))
        
        page = request.args.get('page', 1, type=int)
        
        # Get all customers first, then add transaction info
        customers_data = []
        api_results = {}
        query_customer_list = """
                            SELECT * FROM (
                            SELECT DISTINCT ON (c.id) 
                                c.id, 
                                c.name,
                                c.gender, 
                                c.email, 
                                c.created_at,
                                p.isactive, 
                                p.planstartdate, 
                                p.planexpirydate,
                                c.phone_number,
                                c.profile_image,
                                c.joining_for
                            FROM "Customers" c
                            JOIN "subscription"  p ON c.id = p.customerid::uuid
                            ORDER BY c.id, p.planstartdate DESC
                            ) AS latest_plans
                            ORDER BY planstartdate DESC
                            """
        api_tasks = {
            "customers": partial(run_sql,query_customer_list),
        }

        results = {}
        #login_with_email_password("abhijit.shinde@test.com","india@123")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_key = {
                executor.submit(func): key for key, func in api_tasks.items()
            }

            for future in concurrent.futures.as_completed(future_to_key):
                key = future_to_key[future]
                try:
                    results[key] = future.result()
                except Exception as e:
                    results[key] = f"Error: {str(e)}"

        api_results = results
        print(f"API Results --> {api_results}")
        all_customers = api_results['customers']
        print("Customer Listing -- > ",all_customers)
        if "Error" in all_customers:
            return redirect(url_for("login"))
        customers_data = all_customers
        
        
        # # Simple pagination implementation
        # per_page = 30
        # total = len(customers_data)
        # start = (page - 1) * per_page
        # end = start + per_page
        # items = customers_data[start:end]
        
        # # Create pagination object manually
        # class Pagination:
        #     def __init__(self, page, per_page, total, items):
        #         self.page = page
        #         self.per_page = per_page
        #         self.total = total
        #         self.items = items
        #         self.pages = (total + per_page - 1) // per_page
        #         self.has_prev = page > 1
        #         self.has_next = page < self.pages
        #         self.prev_num = page - 1 if self.has_prev else None
        #         self.next_num = page + 1 if self.has_next else None
                
        #     def iter_pages(self, left_edge=2, right_edge=2, left_current=2, right_current=3):
        #         last = self.pages
        #         for num in range(1, last + 1):
        #             if num <= left_edge or \
        #             (self.page - left_current - 1 < num < self.page + right_current) or \
        #             num > last - right_edge:
        #                 yield num
        
        # customers = Pagination(page, per_page, total, items)
         
        return render_template('customers.html', 
                            customers=customers_data,
                            create_whatsapp_url=create_whatsapp_url,
                            get_whatsapp_expiry_reminder=get_whatsapp_expiry_reminder,
                            date=date)
    except Exception as e:
        print("Inside Except..")
        flash(f"Something went wrong. {e}")
        return redirect(url_for('login'))


@app.route('/investment-summary')
def investment_summary():
    if not is_login_valid():
        return redirect(url_for('login'))
    response = get_investmenttransactionspagedata()

    if response:
        transaction_list = response
        
        print("List --> ",transaction_list)
    else:
        transaction_list = None
        print("L3 enter")
        

    jinv_data = get_investment_details('jayesh thakre')
    ainv_data = get_investment_details('abhijit shinde')
    print("jinv_data -- > ",jinv_data)
    print("ainv_data -- > ",ainv_data)
    if jinv_data:
        
        jinvestment = jinv_data[0]['investment'] if jinv_data[0]['investment']!=None else "0"
        jreturns = jinv_data[0]['returns'] if jinv_data[0]['returns']!=None else "0"
        

    else:
        
        print("L3 enter")
        
    if ainv_data:
        ainvestment = ainv_data[0]['investment'] if ainv_data[0]['investment']!=None else "0"
        areturns = ainv_data[0]['returns'] if ainv_data[0]['returns'] !=None else "0"
        

    else:
        
        print("L3 enter")
            
    
    # Get investment transactions
    investment_transactions = transaction_list
    # Calculate summary for single investor view
    Jaya_total_investment = jinvestment
    Jaya_total_returns = jreturns
    Abhi_total_investment = ainvestment
    Abhi_total_returns = areturns
    
    summary = {
        'Abhi_total_investment': Abhi_total_investment,
        'Abhi_total_returns': Abhi_total_returns,
        'Jaya_total_investment': Jaya_total_investment,
        'Jaya_total_returns': Jaya_total_returns
        
    }
    
    return render_template('investment_summary.html', 
                         investment_transactions=investment_transactions, 
                         summary=summary,
                         format_currency=format_currency)

@app.route('/subcriptions')
def subcriptions():
    if not is_login_valid():
        return redirect(url_for('login'))
    
    #login_with_email_password("abhijit.shinde@test.com","india@123")
    
    subcriptions = get_subcriptionpagedata()
    print("This is ---> ",subcriptions)
    
    return render_template('subcriptions.html', transactions=subcriptions)

# API endpoint for dashboard charts
@app.route('/api/dashboard-data')
def dashboard_data():
    if not is_login_valid():
        return redirect(url_for('login'))
    
    # Last 3 months P&L data
    months_pnl = []
    revenue_data = []
    expense_data = []

    chart_data = get_chart_data()
    if chart_data: 
        for i in chart_data:
            months_pnl.append(i['month'])
            revenue_data.append(i['collection'])
            expense_data.append(i['expense'])
    # ----------->OLD Code <-----------------
    # for i in range(3):
    #     month_date = datetime.now() - timedelta(days=30*i)
    #     month_name = month_date.strftime('%B')
    #     # months.insert(0, month_name)
        
    #     # Calculate revenue for the month
    #     month_transactions = Transaction.query.filter(
    #         extract('month', Transaction.transaction_date) == month_date.month,
    #         extract('year', Transaction.transaction_date) == month_date.year
    #     ).all()
        
    #     revenue = sum(t.final_amount for t in month_transactions)
    #     revenue_data.insert(0, revenue)
        
    #     # Placeholder for expenses
    #     expense_data.insert(0, revenue * 0.3)  # Assuming 30% expenses
    
    # Admission summary (last 3 months)
    months_admission = []
    admission_data = []
    readmission_data = []
    # Admission and reAdmissions chart
    chart_readmission_data = get_admission_chart_data() 
    if chart_readmission_data:
        for i in chart_readmission_data:
            months_admission.append(i['month_label'])
            admission_data.append(i['new_admissions'])
            readmission_data.append(i['readmissions'])
    
    return jsonify({
        'months_pnl': months_pnl,
        'revenue_data':revenue_data,
        'expense_data': expense_data,
        'months_admission': months_admission,
        'admission_data': admission_data,
        'readmission_data': readmission_data
    })

# API endpoint for locker information
@app.route('/api/lockers')
def locker_info():
    if not is_login_valid():
        return redirect(url_for('login'))
    occupied_lockers_data = []
    # Get all lockers with their assignment info
    query = """
select distinct c.name,c.phone_number,s.locker_no,s.planexpirydate FROM subscription s join "Customers" c 
on c.id = s.customerid 
where islocker != 0 and isactive = 1
order by locker_no asc

"""
    occupied_lockers = run_sql(query=query)
    if occupied_lockers != None:
        lockers = occupied_lockers
        for locker in lockers:
            occupied_lockers_data.append({
                'number': locker['locker_no'],
                'status': 'Occupied',
                'customer': locker['name'],
                'contact': locker['phone_number'],
                'assigned_date': date_format(locker['planexpirydate'])
            })
    else:    
        lockers = []
    print(f"Locker details --> {occupied_lockers_data}")
    return jsonify({'lockers': occupied_lockers_data})

@app.route("/open_fastapi/<receipt_id>")
def open_fastapi(receipt_id):
    if receipt_id:
        phone_value = run_sql(f"""SELECT phone_number FROM "Customers" where id = (
SELECT reference_id FROM "Transactions" where receipt_id = '{receipt_id}') """)
    phone_number = phone_value  # You can set dynamically
    
    fastapi_url = f"https://nexgeninvoicetracker.onrender.com/receipt/{receipt_id}/verify"
    
    # HTML that opens the FastAPI URL in a new tab with form POST
    html = f"""
    <form id="redirectForm" action="{fastapi_url}" method="post" target="_blank">
        <input type="hidden" name="phone_number" value="{phone_number}">
    </form>
    <script>
        document.getElementById("redirectForm").submit();
        // Redirect current tab back to /transactions
        window.location.href = "{url_for('transactions')}";
    </script>
    """
    return render_template_string(html)
# Create default admin user
def create_admin():
    try:
        if not User.query.filter_by(email='admin@nexgen.com').first():
            admin = User()
            admin.email = 'admin@nexgen.com'
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
            print("Admin user created successfully")
    except Exception as e:
        print(f"Error creating admin user: {e}")
        # Tables might not exist yet, will be created later
# Monthly Summary rount and logic
PERIOD_START_DAY = 15  # month runs 15th -> 14th of next month

def _to_dt(v):
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v)[:19])  # handles '2025-10-27T05:57:16'

def _period_start(d):
    """Return the date (year, month, 15) of the period this date belongs to."""
    if d.day >= PERIOD_START_DAY:
        return date(d.year, d.month, PERIOD_START_DAY)
    # before the 15th -> belongs to previous month's period
    if d.month == 1:
        return date(d.year - 1, 12, PERIOD_START_DAY)
    return date(d.year, d.month - 1, PERIOD_START_DAY)

def _period_end(start):
    # 14th of the following month
    if start.month == 12:
        return date(start.year + 1, 1, PERIOD_START_DAY - 1)
    return date(start.year, start.month + 1, PERIOD_START_DAY - 1)

@app.route("/monthly-summary")
def monthly_summary():
    if not is_login_valid():
        return redirect(url_for('login'))
    rows = get_transactionspagedata()

    periods = {}
    for t in rows:
        dt = _to_dt(t["transaction_date"])
        start = _period_start(dt.date())
        key = start.strftime("%Y-%m")

        p = periods.setdefault(key, {
            "key": key,
            "label": f"{start.strftime('%b %Y')} ({start.strftime('%d %b %Y')} – {_period_end(start).strftime('%d %b %Y')})",
            "collections": 0, "expenses": 0,
            "cash": 0, "upi": 0, "partial_cash": 0, "partial_upi": 0,
            "txns": [],
        })

        amt = float(t.get("amount") or 0)
        is_credit = (t.get("transaction_type") or "").strip().lower() == "credit"
        is_investment = (t.get("transaction_for") or "").strip().lower() == "investment"
        pm = (t.get("payment_method") or "").strip().lower()

        cash_amt = float(t.get("amount_cash") or 0)
        upi_amt = float(t.get("amount_upi") or 0)
        sign = 1 if is_credit else -1   # debits subtract from the same bucket

        # Line 1 totals
        if is_credit:
            if not is_investment:
                p["collections"] += amt
        else:
            p["expenses"] += amt

        # Line 2 buckets (net of expenses); investment stays excluded
        if not (is_credit and is_investment):
            if pm == "cash":
                p["cash"] += sign * amt
            elif pm == "upi":
                p["upi"] += sign * amt
            elif pm == "partial":
                p["partial_cash"] += sign * cash_amt
                p["partial_upi"] += sign * upi_amt

        p["txns"].append({**t, "dt": dt, "is_credit": is_credit, "is_investment": is_investment})
        
    period_list = sorted(periods.values(), key=lambda x: x["key"], reverse=True)
    print("Test --> ", period_list)
    for p in period_list:
        p["profit"] = p["collections"] - p["expenses"]
        p["txns"].sort(key=lambda x: x["dt"], reverse=True)

    return render_template("monthly_summary.html", months=period_list)


from datetime import datetime   # add at the top of your file if not already imported

TXN_TYPE_TO_DB = {"Credit": "IN", "Debit": "OUT"}

@app.route("/edit-transaction/<txn_id>", methods=["POST"])
def edit_transaction1(txn_id):
    # Need To work on this method more to make sure this works UI already made just need few adjustments...
    # add your existing login check / decorator here
    data = request.get_json(silent=True) or {}
    print("inside edit txn -->", data)

    method = (data.get("payment_method") or "").strip()
    if method not in ("Cash", "UPI", "Partial"):
        return jsonify(status="error", message="Invalid payment method"), 400

    # Type: UI sends Credit/Debit, DB stores IN/OUT
    ui_type = (data.get("transaction_type") or "").strip()
    if ui_type not in TXN_TYPE_TO_DB:
        return jsonify(status="error", message="Invalid type"), 400
    db_txn_type = TXN_TYPE_TO_DB[ui_type]

    # Date, e.g. '2025-11-26T06:41' or '2025-11-26T06:41:42'
    try:
        print("Date received --> ",data.get("transaction_date"))
        new_dt = datetime.fromisoformat((data.get("transaction_date") or "").strip())
        print("New Date --> ", new_dt)
    except ValueError:
        return jsonify(status="error", message="Invalid date"), 400

    try:
        amount = int(round(float(data.get("amount"))))
        cash = int(round(float(data.get("amount_cash") or 0)))
        upi = int(round(float(data.get("amount_upi") or 0)))
        print("inside 2 edit txn -->")

    except (TypeError, ValueError):
        return jsonify(status="error", message="Invalid amount"), 400

    if amount < 0:
        return jsonify(status="error", message="Amount must be greater than 0"), 400

    if method == "Partial":
        if cash + upi != amount:
            return jsonify(status="error",
                           message="Amount must equal Cash + UPI"), 400
    else:
        cash, upi = 0, 0   # matches how non-partial rows are stored today

    try:
        print("inside 3 edit txn -->")

        new_values = {
            "transaction_date": new_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "transaction_type": db_txn_type,          # IN / OUT
            "payment_method": method,
            "amount": amount,
            "amount_cash": cash,
            "amount_upi": upi,
        }

        update_transactions(txn_id, new_values)

        print({"txn_id": txn_id, **new_values})
    except Exception as e:
        print(e)
        return jsonify(status="error", message=str(e)), 500

    return jsonify(status="success")

@app.route('/subcriptions/edit/<receiptid>', methods=['POST'])
def edit_subscription(receiptid):
    try:
        plan = int(request.form['planduerationid'])
        start = request.form['planstartdate']
        end = request.form['planexpirydate']

        if plan not in (1, 2, 3, 4, 5, 6):
            raise ValueError("Invalid plan type")
        start_d = datetime.strptime(start, '%Y-%m-%d').date()
        end_d = datetime.strptime(end, '%Y-%m-%d').date()
        if end_d < start_d:
            raise ValueError("End date cannot be before start date")

        update = {
            'planduerationid': plan,
            'planstartdate': start,
            'planexpirydate': end,
            'isactive': 1 if end_d >= date.today() else 0,
        }
        result = supabase.table('subscription').update(update) \
                    .eq('receiptid', receiptid).execute()

        if not result.data:
            raise ValueError("Receipt not found")

        count = len(result.data)
        flash(f'Updated {count} subscription entr{"y" if count == 1 else "ies"} for receipt {receiptid}.', 'success')
    except Exception as e:
        flash(f'Update failed: {e}', 'danger')
    return redirect(url_for('subcriptions'))