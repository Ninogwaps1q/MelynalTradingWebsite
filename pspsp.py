import sqlite3

conn = sqlite3.connect('database.db')
conn.execute("ALTER TABLE Users ADD COLUMN profile_image TEXT DEFAULT 'default_profile.jpg';")
conn.commit()
conn.close()

print("✅ Column 'profile_image' added successfully!")