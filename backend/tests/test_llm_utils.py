import unittest
from unittest.mock import patch, MagicMock
from app.core.llm_utils import call_llm, LLMError

class TestLLMUtils(unittest.TestCase):

    @patch('app.core.llm_utils.get_http_client')
    def test_call_llm_proxy_success(self, mock_get_client):
        # Scenario 1: Proxy (trust_env=True) succeeds immediately
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "Success via proxy"}}]
        }
        mock_client.post.return_value = mock_response

        result = call_llm("test prompt", summary_mode="online")

        self.assertEqual(result, "Success via proxy")
        mock_get_client.assert_called_once_with(trust_env=True)

    @patch('app.core.llm_utils.doh_dns_bypass')
    @patch('app.core.llm_utils.get_http_client')
    def test_call_llm_proxy_fail_doh_success(self, mock_get_client, mock_doh):
        # Scenario 2: Proxy fails, fallback to DoH succeeds
        mock_client_1 = MagicMock()
        mock_client_1.post.side_effect = Exception("Proxy Blocked")

        mock_client_2 = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "Success via DoH"}}]
        }
        mock_client_2.post.return_value = mock_response

        mock_get_client.side_effect = [mock_client_1, mock_client_2]

        result = call_llm("test prompt", summary_mode="online")

        self.assertEqual(result, "Success via DoH")
        self.assertEqual(mock_get_client.call_count, 2)
        self.assertTrue(mock_get_client.call_args_list[0][1].get('trust_env'))
        self.assertFalse(mock_get_client.call_args_list[1][1].get('trust_env'))
        mock_doh.assert_called_once()

    @patch('app.core.llm_utils.get_http_client')
    def test_call_llm_total_failure(self, mock_get_client):
        # Scenario 3: Total network failure (both proxy and DoH fail)
        mock_client = MagicMock()
        mock_client.post.side_effect = Exception("Connection Timeout")
        mock_get_client.return_value = mock_client

        with self.assertRaises(LLMError) as ctx:
            call_llm("test prompt", summary_mode="online")

        self.assertIn("Connection Timeout", str(ctx.exception))
        self.assertGreaterEqual(mock_get_client.call_count, 2)

if __name__ == '__main__':
    unittest.main()
