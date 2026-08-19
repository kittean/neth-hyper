import eth_account
from eth_account.signers.local import LocalAccount
import json
import os
from hyperliquid.exchange import Exchange
from hyperliquid.info import Info
from dotenv import load_dotenv

def setup(base_url=None, skip_ws=False):
    """
    Sets up the Hyperliquid exchange connection using credentials from environment variables.
    """
    load_dotenv()

    # Load the secret key from environment variables
    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        raise ValueError("SECRET_KEY not found in .env file")

    # Load the account address from environment variables
    address = os.getenv("ACCOUNT_ADDRESS")
    
    # Create an account object from the secret key
    account: LocalAccount = eth_account.Account.from_key(secret_key)
    
    # If no address is provided, use the one derived from the secret key
    if not address:
        address = account.address
        
    print(f"Running with account address: {address}")
    if address != account.address:
        print(f"Running with agent address: {account.address}")

    # Initialize Hyperliquid Info and Exchange objects
    info = Info(base_url, skip_ws)
    user_state = info.user_state(address)
    margin_summary = user_state["marginSummary"]

    # Check if the account has any value
    if float(margin_summary["accountValue"]) == 0:
        print("Not running the example because the provided account has no equity.")
        url = info.base_url.split(".", 1)[1]
        error_string = (
            f"No accountValue:\nIf you think this is a mistake, make sure that {address} has a balance on {url}.\\n"
            "If the address shown is your API wallet address, update the .env file to specify the address of your account."
        )
        raise Exception(error_string)
        
    exchange = Exchange(account, base_url, account_address=address)
    return address, info, exchange

