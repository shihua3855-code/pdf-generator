#!/usr/bin/env python3
"""
Convert HTML to PDF.
"""
import argparse
import sys

def html_to_pdf(input_file, output_file):
    """Convert HTML file to PDF."""
    try:
        try:
            from weasyprint import HTML
            
            HTML(filename=input_file).write_pdf(output_file)
            print(f"PDF generated: {output_file}")
            return True
            
        except ImportError:
            print("Error: WeasyPrint not installed. Install with: pip3 install weasyprint")
            print("On macOS, also run: brew install pango cairo")
            return False
            
    except Exception as e:
        print(f"Error generating PDF: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Convert HTML to PDF')
    parser.add_argument('input', help='Input HTML file')
    parser.add_argument('output', help='Output PDF file')
    
    args = parser.parse_args()
    
    success = html_to_pdf(args.input, args.output)
    sys.exit(0 if success else 1)

if __name__ == '__main__':
    main()
