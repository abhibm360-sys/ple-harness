import pandas as pd

file_path = '/filesystem/Queue/2025-07-14_Active_Queue_Report.xlsx'
df = pd.read_excel(file_path, sheet_name='Active Queue')

# Find all rows where Feeder is ALN-108
aln_108_rows = df[df['Feeder'] == 'ALN-108']

print("Rows with Feeder ALN-108:")
print(aln_108_rows)

# Calculate total capacity on ALN-108
# Capacity column seems to be in format "900 kW" or "1.4 MW"
def parse_capacity(cap_str):
    if not isinstance(cap_str, str):
        return 0.0
    cap_str = cap_str.strip().lower()
    if 'mw' in cap_str:
        return float(cap_str.replace('mw', '').strip()) * 1000
    elif 'kw' in cap_str:
        return float(cap_str.replace('kw', '').strip())
    else:
        # Try to just convert to float if it's just a number
        try:
            return float(cap_str)
        except ValueError:
            return 0.0

aln_108_rows['Capacity_kW'] = aln_108_rows['Capacity'].apply(parse_capacity)
total_capacity_kw = aln_108_rows['Capacity_kW'].sum()

print(f"\nTotal capacity on ALN-108: {total_capacity_kw} kW")
