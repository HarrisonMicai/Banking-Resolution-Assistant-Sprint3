import sqlite3

# Connect to database
conn = sqlite3.connect('customer.db')
cursor = conn.cursor()

# Get all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = cursor.fetchall()
print('Available tables:')
for table in tables:
    print(f'  - {table[0]}')

# Try to find thread_id for complaint 2
print('\n--- Looking for complaint 2 ---')
for table_name in [t[0] for t in tables]:
    try:
        cursor.execute(f'PRAGMA table_info({table_name})')
        columns = cursor.fetchall()
        col_names = [col[1] for col in columns]
        
        if 'complaint_id' in col_names and 'thread_id' in col_names:
            cursor.execute(f'SELECT * FROM {table_name} WHERE complaint_id = 2')
            result = cursor.fetchone()
            if result:
                print(f'\nFound in table: {table_name}')
                print(f'Result: {result}')
                # Print column names with values
                for i, col_name in enumerate(col_names):
                    print(f'  {col_name}: {result[i]}')
    except Exception as e:
        pass

conn.close()
