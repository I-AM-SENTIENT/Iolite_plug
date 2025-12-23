import pandas as pd
import re
from datetime import datetime


def accepted_files():
    return ".csv"

def correct_format():

    IoLog.debug("correct_format for called on file = %s"%(importer.fileName))

    if importer.fileName.endswith('csv'):
        IoLog.debug("Checking within .csv file...")
        regex = r"LabBook - Filename"
        with open(importer.fileName) as f:
            match = re.search(regex, f.read(), re.MULTILINE)
            if match:
                IoLog.debug(".csv file matched the regex.")
                return True
            else:
                IoLog.debug(".csv file did not match the regex.")

    return False


def import_data():
    IoLog.debug("import_data called on file = %s" % (importer.fileName,))

    # Read semicolon-delimited CSV (LabBook export) and strip column names
    df = pd.read_csv(importer.fileName, sep=';', skipinitialspace=True, engine='python')
    df.columns = [c.strip() for c in df.columns]

    # Find timestamp column
    timestamp_cols = [c for c in df.columns if 'timestamp' in c.lower()]
    if not timestamp_cols:
        IoLog.error("Couldn't find a timestamp column in file")
        importer.message('Error during import')
        importer.progress(100)
        importer.finished()
        return

    timestamp_col = timestamp_cols[0]

    # Parse timestamps (example format in file: 12/3/2025 3:01:14 PM)
    times = pd.to_datetime(df[timestamp_col].astype(str).str.strip(), format='%m/%d/%Y %I:%M:%S %p', errors='coerce')
    if times.isna().any():
        # Fallback to automatic parsing if strict format failed for some rows
        times = pd.to_datetime(df[timestamp_col].astype(str).str.strip(), errors='coerce')

    if times.isna().all():
        IoLog.error("Failed to parse timestamps")
        importer.message('Error during import')
        importer.progress(100)
        importer.finished()
        return

    start_dt = times.iloc[0]
    # elapsed seconds from start
    df['Time [Sec]'] = (times - start_dt).dt.total_seconds()

    # Identify numeric/value columns (those that end with 'Value' or contain 'Static')
    value_cols = [c for c in df.columns if re.search(r'Value\s*$', c, re.I) or 'static' in c.lower()]

    if not value_cols:
        IoLog.error("No value columns found to import")
        importer.message('Error during import')
        importer.progress(100)
        importer.finished()
        return

    def normalize_label(token):
        token = token.strip()
        # if like '6Li' or '7Li' -> 'Li7'
        m = re.match(r'^([\d.]+)\s*([A-Za-z]+)$', token)
        if m:
            mass = m.group(1)
            elem = m.group(2)
            mass = mass if '.' in mass else str(int(float(mass)))
            return f"{elem}{mass}"
        # if like '6.50 m/z' -> '6_50_m_z'
        m = re.match(r'^([\d.]+)\s*(?:m\/?z)$', token, re.I)
        if m:
            return f"{m.group(1).replace('.', '_')}_m_z"
        # fallback: keep alnum and replace spaces with '_'
        cleaned = re.sub(r'[^0-9A-Za-z\._-]', '_', token)
        return cleaned

    # Build a mapping of original column -> nice name and numeric series
    series_map = []
    for col in value_cols:
        # token often like 'Static 1:6Li - Value' -> take part after ':' and before '-'
        token = col.split(':')[-1].split('-')[0].strip()
        name = normalize_label(token)
        # coerce to numeric
        vals = pd.to_numeric(df[col].astype(str).str.strip().replace('', 'nan'), errors='coerce')
        series_map.append((name, vals.values))

    # Add each series to iolite
    for name, vals in series_map:
        data.addDataToInput(name, df['Time [Sec]'].values, vals, {"machineName": "Neoma"})

    # Now calculate Total Beam
    data.calculateTotalBeam()

    # Metadata: start and end datetimes
    from datetime import timedelta
    end_dt = start_dt + timedelta(seconds=float(df['Time [Sec]'].iloc[-1]))

    data.createFileSampleMetadata("sample_name", start_dt, end_dt, importer.fileName)
    data.createImportedFileMetadata(start_dt, end_dt, importer.fileName, datetime.now(), len(df.index), [name for name, _ in series_map])

    importer.message('Finished')
    importer.progress(100)
    importer.finished()
