from flask import Flask, render_template, request, redirect, url_for
from homeharvest import scrape_property
import sqlite3
import pandas as pd

app = Flask(__name__)
DB_FILE = "mls.db"

# Master list used to pre-populate the database on first launch
INITIAL_MLS_DATA = {
    # Florida
    "ORFL": "Stellar MLS",
    "MFRMLS": "Stellar MLS",
    "STELLAR": "Stellar MLS",
    "FMFL": "Florida Gulf Coast MLS",
    "NAFL": "Naples Area MLS",
    "MIAMI": "Miami Association of REALTORS",
    "BMLS": "BeachesMLS",
    "SEF": "South East Florida MLS",
    "FLFL": "Florida Statewide Feed",
    
    # Tennessee
    "KAARMLS": "East Tennessee Knoxville MLS",
    "KAAR": "East Tennessee Knoxville MLS",
    "REALTRACS": "RealTracs (Nashville)",
    "MAAR": "Memphis Area Association of REALTORS",
    
    # Mid-Atlantic & Northeast
    "MRIS": "Bright MLS",
    "BRIGHT": "Bright MLS",
    "MLSPIN": "MLS Property Information Network (MA)",
    "GSMLS": "Garden State MLS (NJ)",
    "NJMLS": "New Jersey MLS",
    "ONEKEY": "OneKey MLS (NY)",
    "SMARTMLS": "SmartMLS (CT)",
    
    # West Coast
    "CRMLS": "California Regional MLS",
    "SDCA": "San Diego MLS",
    "MRCA": "San Diego MLS",
    "BAREIS": "Bay Area Real Estate Information Services",
    "SFAR": "San Francisco Association of REALTORS",
    "METROLIST": "MetroList Services (NorCal)",
    "NWMLS": "Northwest Multiple Listing Service (WA)",
    "RMLS": "Regional Multiple Listing Service (OR)",
    
    # South & Texas
    "FMLS": "First Multiple Listing Service (GA)",
    "GAMLS": "Georgia MLS",
    "NTREIS": "North Texas Real Estate Information Systems",
    "HAR": "Houston Association of REALTORS",
    "ACTRIS": "Austin Board of REALTORS",
    "ABR": "Austin Board of REALTORS",
    "SABOR": "San Antonio Board of REALTORS",
    "CMLS": "Canopy MLS (NC/SC)",
    "CANOPY": "Canopy MLS (NC/SC)",
    "TMLS": "Triangle MLS (NC)",
    
    # Midwest & Mountain
    "MRED": "Midwest Real Estate Data (IL)",
    "MARIS": "Mid America Regional Information Systems (MO)",
    "HEARTLAND": "Heartland MLS (KS/MO)",
    "ARMLS": "Arizona Regional MLS",
    "GLVAR": "Greater Las Vegas Association of REALTORS",
    "RECOLORADO": "REcolorado",
    "RECOL": "REcolorado",
    "IRES": "Information Real Estate Services (CO)",
    "UTAHREALESTATE": "Utah Real Estate",
    "URE": "Utah Real Estate",
    "WFRMLS": "Wasatch Front Regional MLS (UT)",
    "MIMN": "Northstar MLS"
}

def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db_connection() as conn:
        # Create table if it doesn't exist
        conn.execute('''
            CREATE TABLE IF NOT EXISTS mls_mapping (
                raw_code TEXT PRIMARY KEY,
                clean_name TEXT NOT NULL
            )
        ''')
        
        # Loop through the dictionary and insert rows
        # INSERT OR IGNORE avoids throwing errors if the codes already exist
        for code, name in INITIAL_MLS_DATA.items():
            conn.execute('''
                INSERT OR IGNORE INTO mls_mapping (raw_code, clean_name) 
                VALUES (?, ?)
            ''', (code.strip().upper(), name.strip()))
            
        conn.commit()

# Initialize the database and load seed data
init_db()

def get_all_mappings():
    with get_db_connection() as conn:
        rows = conn.execute('SELECT * FROM mls_mapping').fetchall()
        return {row['raw_code']: row['clean_name'] for row in rows}

@app.route('/', methods=['GET', 'POST'])
def index():
    results = None
    error = None
    mappings = get_all_mappings()

    if request.method == 'POST':
        city = request.form.get('city')
        state = request.form.get('state')

        if city and state:
            location_query = f"{city.strip()}, {state.strip()}"
            try:
                properties = scrape_property(
                    location=location_query, 
                    listing_type="sold", 
                    past_days=30
                )
                
                # Check if data exists and contains both required columns
                if properties is not None and not properties.empty and 'mls' in properties.columns and 'site_name' in properties.columns:
                    
                    # 1. Standardize the raw MLS codes
                    properties['clean_mls_key'] = properties['mls'].apply(
                        lambda x: str(x).strip().upper() if pd.notna(x) else None
                    )
                    
                    # 2. Define the exact display order requested
                    target_site_order = ["zillow", "realtor.com", "redfin"]
                    
                    # Catch any unexpected site names just in case
                    found_sites = properties['site_name'].dropna().unique().tolist()
                    for site in found_sites:
                        if site not in target_site_order:
                            target_site_order.append(site)
                    
                    site_data_blocks = []
                    total_valid = 0

                    # 3. Group the data by website
                    for site in target_site_order:
                        site_df = properties[properties['site_name'] == site]
                        
                        if not site_df.empty:
                            mls_counts = site_df['clean_mls_key'].dropna().value_counts()
                            
                            if not mls_counts.empty:
                                site_total = int(mls_counts.sum())
                                total_valid += site_total
                                
                                processed_counts = []
                                for raw_code, count in mls_counts.items():
                                    is_mapped = raw_code in mappings
                                    processed_counts.append({
                                        "raw_code": raw_code,
                                        "display_name": mappings.get(raw_code, raw_code),
                                        "count": count,
                                        "is_mapped": is_mapped
                                    })
                                
                                # Format the site name to look professional
                                display_site = site.capitalize() if site != "realtor.com" else "Realtor.com"
                                
                                site_data_blocks.append({
                                    "site_name": display_site,
                                    "total": site_total,
                                    "mls_counts": processed_counts
                                })

                    if site_data_blocks:
                        results = {
                            "location": location_query, 
                            "sites": site_data_blocks, 
                            "total": total_valid
                        }
                    else:
                        error = f"No distinct MLS data found across the platforms for {location_query}."
                else:
                    error = f"No valid listings found for {location_query}."
            except Exception as e:
                error = f"An error occurred: {str(e)}"

    return render_template('index.html', results=results, error=error)

@app.route('/save-mapping', methods=['POST'])
def save_mapping():
    raw_code = request.form.get('raw_code').strip().upper()
    clean_name = request.form.get('clean_name').strip()
    
    if raw_code and clean_name:
        with get_db_connection() as conn:
            # INSERT OR REPLACE ensures manual additions/edits from the UI overwrite old values
            conn.execute('''
                INSERT OR REPLACE INTO mls_mapping (raw_code, clean_name) 
                VALUES (?, ?)
            ''', (raw_code, clean_name))
            conn.commit()
            
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)