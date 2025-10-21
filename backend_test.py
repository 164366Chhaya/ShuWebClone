import requests
import sys
import time
import json
from datetime import datetime

class ShuWebCloneAPITester:
    def __init__(self, base_url="https://web-archiver.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.tests_run = 0
        self.tests_passed = 0
        self.clone_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, timeout=30):
        """Run a single API test"""
        url = f"{self.api_url}/{endpoint}" if endpoint else f"{self.api_url}/"
        headers = {'Content-Type': 'application/json'}

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=timeout)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=timeout)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=headers, timeout=timeout)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    print(f"   Response: {json.dumps(response_data, indent=2)[:200]}...")
                    return True, response_data
                except:
                    return True, {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Error: {response.text}")
                return False, {}

        except requests.exceptions.Timeout:
            print(f"❌ Failed - Request timeout after {timeout}s")
            return False, {}
        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_root_endpoint(self):
        """Test root API endpoint"""
        return self.run_test("Root API Endpoint", "GET", "", 200)

    def test_start_clone(self, url="https://example.com", depth=1, same_domain_only=True):
        """Test starting a clone"""
        data = {
            "url": url,
            "depth": depth,
            "same_domain_only": same_domain_only
        }
        success, response = self.run_test("Start Clone", "POST", "clone", 200, data)
        if success and 'clone_id' in response:
            self.clone_id = response['clone_id']
            print(f"   Clone ID: {self.clone_id}")
        return success, response

    def test_get_clone_status(self):
        """Test getting clone status"""
        if not self.clone_id:
            print("❌ No clone ID available for status test")
            return False, {}
        
        return self.run_test("Get Clone Status", "GET", f"clone/{self.clone_id}/status", 200)

    def test_list_clones(self):
        """Test listing all clones"""
        return self.run_test("List Clones", "GET", "clones", 200)

    def test_update_clone(self, domain="example.com"):
        """Test updating/re-cloning a site"""
        data = {
            "url": f"https://{domain}",
            "depth": 1,
            "same_domain_only": True
        }
        return self.run_test("Update Clone", "PUT", f"clone/{domain}/update", 200, data)

    def test_invalid_url_clone(self):
        """Test cloning with invalid URL"""
        data = {
            "url": "invalid-url",
            "depth": 1,
            "same_domain_only": True
        }
        success, response = self.run_test("Invalid URL Clone", "POST", "clone", 422, data)
        # 422 is expected for validation error, but let's also accept 400
        if not success:
            success, response = self.run_test("Invalid URL Clone (400)", "POST", "clone", 400, data)
        return success, response

    def test_clone_with_different_depths(self):
        """Test cloning with different depth values"""
        depths = [0, 1, 2]
        results = []
        
        for depth in depths:
            data = {
                "url": "https://httpbin.org",  # Simple test site
                "depth": depth,
                "same_domain_only": True
            }
            success, response = self.run_test(f"Clone with depth {depth}", "POST", "clone", 200, data)
            results.append(success)
            
            if success:
                # Wait a bit and check status
                time.sleep(2)
                clone_id = response.get('clone_id')
                if clone_id:
                    status_success, status_response = self.run_test(
                        f"Status for depth {depth}", "GET", f"clone/{clone_id}/status", 200
                    )
                    results.append(status_success)
        
        return all(results), results

    def wait_for_clone_completion(self, max_wait=60):
        """Wait for clone to complete"""
        if not self.clone_id:
            return False
        
        print(f"\n⏳ Waiting for clone {self.clone_id} to complete (max {max_wait}s)...")
        start_time = time.time()
        
        while time.time() - start_time < max_wait:
            success, response = self.run_test("Check Clone Progress", "GET", f"clone/{self.clone_id}/status", 200)
            if success:
                status = response.get('status')
                pages_crawled = response.get('pages_crawled', 0)
                current_page = response.get('current_page', '')
                
                print(f"   Status: {status}, Pages: {pages_crawled}, Current: {current_page}")
                
                if status == 'completed':
                    print(f"✅ Clone completed! {pages_crawled} pages crawled")
                    return True
                elif status == 'failed':
                    error = response.get('error', 'Unknown error')
                    print(f"❌ Clone failed: {error}")
                    return False
            
            time.sleep(3)
        
        print(f"⏰ Clone did not complete within {max_wait}s")
        return False

def main():
    print("🚀 Starting ShuWebClone API Tests")
    print("=" * 50)
    
    tester = ShuWebCloneAPITester()
    
    # Test 1: Root endpoint
    tester.test_root_endpoint()
    
    # Test 2: List clones (should work even if empty)
    tester.test_list_clones()
    
    # Test 3: Start a simple clone
    success, response = tester.test_start_clone("https://example.com", 1, True)
    
    if success:
        # Test 4: Get clone status
        tester.test_get_clone_status()
        
        # Test 5: Wait for completion (with shorter timeout for testing)
        tester.wait_for_clone_completion(30)
        
        # Test 6: List clones again (should show our clone)
        tester.test_list_clones()
        
        # Test 7: Update clone
        tester.test_update_clone("example.com")
    
    # Test 8: Invalid URL handling
    tester.test_invalid_url_clone()
    
    # Test 9: Different depths
    tester.test_clone_with_different_depths()
    
    # Print final results
    print("\n" + "=" * 50)
    print(f"📊 Final Results: {tester.tests_passed}/{tester.tests_run} tests passed")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed!")
        return 0
    else:
        print("⚠️  Some tests failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())