import sys

content = open("Caddyfile").read()
if "handle_path /api/social/* {" not in content:
    old_block = """  handle_path /api/langgraph/* {
    reverse_proxy langgraph:8123
  }"""
    
    new_block = """  handle_path /api/langgraph/* {
    reverse_proxy langgraph:8123
  }

  handle_path /api/social/* {
    reverse_proxy backend:8001
  }

  handle_path /api/auth/* {
    reverse_proxy backend:8001
  }"""
    
    # We also might want to map just `/api/*` if we don't want to maintain individual ones.
    # Wait, the auth paths are /auth/login, /token in backend_server.py
    
open("Caddyfile", "w").write(content)
