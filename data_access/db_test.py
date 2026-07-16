import psycopg2

conn = psycopg2.connect(
    host="localhost",
    port=5432,
    dbname="data_nexus",
    user="postgres",
    password="test12345",   #not real pw
)

print("Connected successfully!")
conn.close()