import os
import zlib
import json
import sys

def convert_jsonz_to_txt(input_path, output_path):
    """Decompresses a .jsonz history file and saves it as a human-readable .txt file."""
    try:
        with open(input_path, 'rb') as f:
            raw_data = f.read()
            # Decompress zlib data
            decompressed_data = zlib.decompress(raw_data)
            # Parse JSON
            messages = json.loads(decompressed_data.decode('utf-8'))
            
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(f"--- Serenity History Export: {os.path.basename(input_path)} ---\n\n")
            for msg in messages:
                role = msg.get('role', 'unknown').upper()
                content = msg.get('content', '')
                
                # Clean up role names for readability
                if role == 'ASSISTANT': role = 'SERENITY'
                elif role == 'USER': role = 'YOU'
                
                f.write(f"{role}:\n{content}\n")
                f.write("-" * 50 + "\n\n")
        return True
    except Exception as e:
        print(f"Error converting {input_path}: {e}")
        return False

def main():
    # Target the History directory relative to this script
    # s:\SerenityPC\History\jsonz to txt\jsonz_to_txt.py
    # So history is one level up.
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    print(f"Scanning for .jsonz files in: {current_dir}")
    count = 0
    for file in os.listdir(current_dir):
        if file.endswith(".jsonz"):
            input_path = os.path.join(current_dir, file)
            # Save as original_filename.txt in the same local directory
            output_name = file.replace(".jsonz", ".txt")
            output_path = os.path.join(current_dir, output_name)
            
            if convert_jsonz_to_txt(input_path, output_path):
                print(f" > Converted: {file} -> {output_name}")
                count += 1
                
    print(f"\nSuccess! {count} files converted in: {current_dir}")

if __name__ == "__main__":
    main()
