"""
End-to-End Test Script for Milestone 3 Phase 1
Tests: Upload PDF → Process → Retrieve Audit Trail
"""
import requests
import json
from pathlib import Path

# Configuration
API_BASE_URL = "http://localhost:8000"
TEST_PDF_PATH = Path("artifacts/test_invoice.pdf")

def test_health_check():
    """Test 1: Health check endpoint"""
    print("\n🔍 Test 1: Health Check")
    response = requests.get(f"{API_BASE_URL}/health")
    assert response.status_code == 200, f"Health check failed: {response.status_code}"
    data = response.json()
    assert data["status"] == "healthy", f"Unexpected health status: {data['status']}"
    print("✅ Health check passed")
    return data

def test_process_pdf():
    """Test 2: Process PDF through Orchestrator"""
    print("\n🔍 Test 2: Process PDF")
    
    if not TEST_PDF_PATH.exists():
        print("⚠️  Test PDF not found, creating minimal PDF...")
        pdf_content = b"%PDF-1.4\n%\xE2\xE3\xCF\xD3\n1 0 obj\n<<\n/Type /Catalog\n/Pages 2 0 R\n>>\nendobj\nxref\n0 2\ntrailer\n<<\n/Size 2\n/Root 1 0 R\n>>\nstartxref\n100\n%%EOF"
        TEST_PDF_PATH.parent.mkdir(parents=True, exist_ok=True)
        TEST_PDF_PATH.write_bytes(pdf_content)
    
    files = {"file": ("test_invoice.pdf", open(TEST_PDF_PATH, "rb"), "application/pdf")}
    data = {
        "context": json.dumps({
            "tenant_id": "test-tenant-e2e",
            "pipeline": "enterprise"
        })
    }
    
    response = requests.post(f"{API_BASE_URL}/v1/process/pdf", files=files, data=data)
    
    assert response.status_code == 202, f"Process failed: {response.status_code} - {response.text}"
    result = response.json()
    
    print(f"✅ Processing completed")
    print(f"   Execution ID: {result['execution_id']}")
    print(f"   Status: {result['status']}")
    print(f"   Message: {result['message']}")
    print(f"   Trace ID: {result['trace_id']}")
    
    return result

def test_audit_trail(execution_id):
    """Test 3: Retrieve audit trail"""
    print(f"\n🔍 Test 3: Retrieve Audit Trail for {execution_id}")
    
    response = requests.get(f"{API_BASE_URL}/v1/audit/{execution_id}")
    
    assert response.status_code == 200, f"Audit retrieval failed: {response.status_code} - {response.text}"
    audit = response.json()
    
    print(f"✅ Audit trail retrieved")
    print(f"   Final Status: {audit['final_status']}")
    print(f"   Trust Score: {audit['trust_score']}")
    print(f"   Total Events: {len(audit['events'])}")
    print(f"   Duration: {audit['start_time']} → {audit['end_time']}")
    
    print(f"\n   📊 Event Breakdown:")
    for event in audit['events']:
        print(f"      [{event['event_index']}] {event['stage']}: {event['status']}")
    
    event_indices = [e['event_index'] for e in audit['events']]
    assert event_indices == sorted(event_indices), "Events not properly ordered by event_index!"
    
    return audit

def run_e2e_test():
    """Run complete end-to-end test"""
    print("=" * 60)
    print("🚀 Milestone 3 Phase 1: End-to-End Test")
    print("=" * 60)
    
    try:
        # Test 1: Health
        health = test_health_check()
        
        # Test 2: Process PDF
        result = test_process_pdf()
        execution_id = result['execution_id']
        
        # Test 3: Audit Trail
        audit = test_audit_trail(execution_id)
        
        # Final validation
        print("\n" + "=" * 60)
        print("✅ ALL TESTS PASSED!")
        print("=" * 60)
        print(f"\n📈 Summary:")
        print(f"   - Orchestrator Integration: ✅")
        print(f"   - Audit Event Persistence: ✅")
        print(f"   - Event Ordering (event_index): ✅")
        print(f"   - Trust Score Calculation: {audit['trust_score']:.2f}")
        print(f"   - Pipeline Stages: {len(audit['events'])}")
        
        return True
        
    except AssertionError as e:
        print(f"\n❌ TEST FAILED: {e}")
        return False
    except requests.exceptions.ConnectionError:
        print(f"\n❌ CONNECTION ERROR: Is the API running at {API_BASE_URL}?")
        print(f"   Start with: uvicorn api.main:app --reload")
        return False
    except Exception as e:
        print(f"\n❌ UNEXPECTED ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = run_e2e_test()
    exit(0 if success else 1)
