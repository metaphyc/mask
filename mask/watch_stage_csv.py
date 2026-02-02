#!/usr/bin/env python3
"""
Real-time script to monitor Git repository changes and stage CSV files without ERROR content.

This script continuously watches the repository for changes and automatically stages
CSV files that don't contain the string "ERROR" (case-sensitive).
"""

import subprocess
import os
import sys
import time
from datetime import datetime
from pathlib import Path


class CSVStager:
    def __init__(self, check_interval=5):
        self.check_interval = check_interval
        self.staged_files = set()
        self.skipped_files = set()
    
    def log(self, message):
        """Output log message with timestamp."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{timestamp}] {message}")
    
    def run_command(self, cmd):
        """Run a shell command and return output."""
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            return result.stdout, result.stderr, result.returncode
        except Exception as e:
            self.log(f"❌ Error running command: {e}")
            return "", str(e), 1
    
    def get_changed_csv_files(self):
        """Get list of CSV files with changes (unstaged and untracked)."""
        # Get unstaged changes
        stdout, _, _ = self.run_command("git diff --name-only")
        unstaged_files = {f.strip() for f in stdout.split('\n') if f.strip() and f.endswith('.csv')}
        
        # Get untracked files
        stdout, _, _ = self.run_command("git ls-files --others --exclude-standard")
        untracked_files = {f.strip() for f in stdout.split('\n') if f.strip() and f.endswith('.csv')}
        
        return unstaged_files | untracked_files
    
    def file_contains_error(self, filepath):
        """Check if a file contains 'ERROR' (case-sensitive)."""
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                return 'ERROR' in content
        except Exception as e:
            self.log(f"⚠️  Error reading file {filepath}: {e}")
            return True  # Default to True to avoid staging potentially problematic files
    
    def process_csv_files(self, csv_files):
        """Process CSV files and stage those without ERROR."""
        if not csv_files:
            return
        
        # Find new files: exclude only skipped files (re-check staged files if modified)
        # Why: Staged files may have been modified after staging and need re-checking
        new_files = csv_files - self.skipped_files
        
        if not new_files:
            return
        
        self.log(f"🔍 Found {len(new_files)} new CSV file(s) to check:")
        
        for filepath in new_files:
            if not os.path.exists(filepath):
                self.log(f"⚠️  File not found: {filepath}")
                continue
            
            if self.file_contains_error(filepath):
                self.log(f"⏭️  Skipping {filepath} (contains ERROR)")
                self.skipped_files.add(filepath)
                
                # If file was previously staged, unstage it (now corrupted)
                if filepath in self.staged_files:
                    self.run_command(f"git reset '{filepath}'")
                    self.staged_files.discard(filepath)
                    self.log(f"⚠️  Unstaged {filepath} (contains ERROR)")
            else:
                # Stage the file (works for new files and modified files)
                _, stderr, returncode = self.run_command(f"git add '{filepath}'")
                if returncode == 0:
                    self.log(f"✅ Staged {filepath}")
                    self.staged_files.add(filepath)
                else:
                    self.log(f"❌ Failed to stage {filepath}: {stderr}")
    
    def run(self):
        """Main watch loop."""
        self.log("🚀 Starting real-time CSV file watcher...")
        self.log(f"📋 Check interval: {self.check_interval} seconds")
        self.log("⏸️  Press Ctrl+C to stop\n")
        
        try:
            while True:
                csv_files = self.get_changed_csv_files()
                
                if csv_files:
                    self.process_csv_files(csv_files)
                
                time.sleep(self.check_interval)
        
        except KeyboardInterrupt:
            self.log("\n\n🛑 Watcher stopped by user")
            self.log(f"📊 Summary: {len(self.staged_files)} file(s) staged, {len(self.skipped_files)} file(s) skipped")
            sys.exit(0)
        except Exception as e:
            self.log(f"❌ Error: {e}")
            sys.exit(1)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Real-time CSV file watcher for Git repository")
    parser.add_argument("--interval", type=int, default=5, help="Check interval in seconds (default: 5)")
    args = parser.parse_args()
    
    stager = CSVStager(check_interval=args.interval)
    stager.run()
