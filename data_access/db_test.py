import psycopg2

conn = psycopg2.connect(
    host="localhost",
    port=5432,
    dbname="data_nexus",
    user="postgres",
    password="TestPassword12345",
)

print("Connected successfully!")
conn.close()