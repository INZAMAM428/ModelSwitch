"""An application whose provider can be switched by changing one configuration line."""
import sys
from pathlib import Path
from modelswitch.providers import chat

if __name__=="__main__":
    print(chat(Path(__file__).parent," ".join(sys.argv[1:]) or "I lost my authenticator phone. Can you help me sign in?"))
