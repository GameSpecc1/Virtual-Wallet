from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional
from uuid import uuid4, UUID
from datetime import datetime
import json

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

# -----------------------------
# Domain dataclasses & helpers
# -----------------------------

@dataclass
class Transaction:
    id: UUID
    type: str  # 'deposit' | 'withdrawal' | 'transfer'
    amount: float
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    meta: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Account:
    id: UUID
    holder: str
    balance: float = 0.0
    account_type: str = "Checking"
    currency: str = "USD"
    status: str = "Active"
    limit: float = 5000.0
    overdraft: float = 0.0
    interest_rate: float = 0.0
    created_at: str = field(default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d"))
    last_accessed: str = field(default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d"))
    notifications: bool = True
    security_level: str = "Medium"
    language: str = "English"
    timezone: str = "UTC"
    privacy_settings: Dict = field(default_factory=lambda: {"share_data": False})
    transactions: List[Transaction] = field(default_factory=list)

    # --------- Basic operations (behave like your previous functions) ---------
    def deposit(self, amount: float) -> float:
        if amount <= 0:
            raise ValueError("Deposit amount must be positive")
        self.balance += amount
        txn = Transaction(id=uuid4(), type="deposit", amount=amount)
        self.transactions.append(txn)
        self.touch()
        return self.balance

    def withdraw(self, amount: float) -> float:
        if amount <= 0:
            raise ValueError("Withdrawal amount must be positive")
        available = self.balance + self.overdraft
        if amount > available:
            raise ValueError("Insufficient funds")
        self.balance -= amount
        txn = Transaction(id=uuid4(), type="withdrawal", amount=amount)
        self.transactions.append(txn)
        self.touch()
        return self.balance

    def transfer_to(self, target: "Account", amount: float) -> bool:
        if amount <= 0:
            raise ValueError("Transfer amount must be positive")
        if self.balance + self.overdraft < amount:
            raise ValueError("Insufficient funds to transfer")
        self.balance -= amount
        target.balance += amount
        tx_out = Transaction(id=uuid4(), type="transfer", amount=amount, meta={"to": str(target.id)})
        tx_in = Transaction(id=uuid4(), type="transfer", amount=amount, meta={"from": str(self.id)})
        self.transactions.append(tx_out)
        target.transactions.append(tx_in)
        self.touch()
        target.touch()
        return True

    def apply_interest(self, years: float) -> float:
        if years <= 0:
            raise ValueError("Time must be positive")
        interest = self.balance * self.interest_rate * years
        self.balance += interest
        txn = Transaction(id=uuid4(), type="deposit", amount=interest, meta={"interest": True})
        self.transactions.append(txn)
        self.touch()
        return interest

    # --------- Utilities ---------
    def get_summary(self) -> str:
        return f"Account {self.id} ({self.holder}) - Balance: {self.balance} {self.currency}"

    def get_transaction_history(self) -> List[Dict]:
        return [t.to_dict() for t in self.transactions]

    def touch(self):
        self.last_accessed = datetime.utcnow().strftime("%Y-%m-%d")

    def to_dict(self) -> Dict:
        d = asdict(self)
        # convert transactions (dataclasses -> dict)
        d["transactions"] = [t.to_dict() for t in self.transactions]
        d["id"] = str(self.id)
        return d


# -----------------------------
# Manager (acts like your procedural collection of functions)
# -----------------------------

class AccountManager:
    def __init__(self):
        self._accounts: Dict[UUID, Account] = {}

    def create_account(self, holder: str, initial_deposit: float = 0.0, **kwargs) -> Account:
        acct = Account(id=uuid4(), holder=holder, balance=initial_deposit, **kwargs)
        self._accounts[acct.id] = acct
        return acct

    def get_account(self, account_id: str) -> Account:
        try:
            uid = UUID(account_id)
        except Exception:
            raise KeyError("Invalid account id format")
        acct = self._accounts.get(uid)
        if not acct:
            raise KeyError("Account not found")
        return acct

    def delete_account(self, account_id: str) -> bool:
        uid = UUID(account_id)
        if uid in self._accounts:
            del self._accounts[uid]
            return True
        return False

    def transfer(self, from_id: str, to_id: str, amount: float) -> bool:
        src = self.get_account(from_id)
        dst = self.get_account(to_id)
        return src.transfer_to(dst, amount)

    def save_to_file(self, path: str):
        dump = {str(k): v.to_dict() for k, v in self._accounts.items()}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dump, f, indent=2)

    def load_from_file(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self._accounts.clear()
        for k, v in raw.items():
            acct = Account(
                id=UUID(k),
                holder=v.get("holder", ""),
                balance=v.get("balance", 0.0),
                account_type=v.get("account_type", "Checking"),
                currency=v.get("currency", "USD"),
                status=v.get("status", "Active"),
                limit=v.get("limit", 5000.0),
                overdraft=v.get("overdraft", 0.0),
                interest_rate=v.get("interest_rate", 0.0),
                created_at=v.get("created_at", "2020-01-01"),
                last_accessed=v.get("last_accessed", "2020-01-01"),
                notifications=v.get("notifications", True),
                security_level=v.get("security_level", "Medium"),
                language=v.get("language", "English"),
                timezone=v.get("timezone", "UTC"),
                privacy_settings=v.get("privacy_settings", {"share_data": False}),
                transactions=[Transaction(**t) for t in v.get("transactions", [])],
            )
            self._accounts[acct.id] = acct

    def list_accounts(self) -> List[Dict]:
        return [a.to_dict() for a in self._accounts.values()]


# -----------------------------
# FastAPI (lightweight API example)
# -----------------------------

app = FastAPI(title="Banking Module API")
manager = AccountManager()

# Pydantic schemas for request / response validation
class CreateAccountIn(BaseModel):
    holder: str = Field(..., example="Jane Doe")
    initial_deposit: Optional[float] = Field(0.0, ge=0.0)

class AmountIn(BaseModel):
    amount: float = Field(..., gt=0)

class TransferIn(BaseModel):
    to_account_id: str
    amount: float = Field(..., gt=0)


@app.post("/accounts", status_code=201)
def create_account(payload: CreateAccountIn):
    acct = manager.create_account(holder=payload.holder, initial_deposit=payload.initial_deposit)
    return acct.to_dict()


@app.get("/accounts")
def list_accounts():
    return manager.list_accounts()


@app.get("/accounts/{account_id}")
def get_account(account_id: str):
    try:
        acct = manager.get_account(account_id)
        return acct.to_dict()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/accounts/{account_id}/deposit")
def deposit(account_id: str, payload: AmountIn):
    try:
        acct = manager.get_account(account_id)
        acct.deposit(payload.amount)
        return acct.to_dict()
    except KeyError:
        raise HTTPException(status_code=404, detail="Account not found")
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.post("/accounts/{account_id}/withdraw")
def withdraw(account_id: str, payload: AmountIn):
    try:
        acct = manager.get_account(account_id)
        acct.withdraw(payload.amount)
        return acct.to_dict()
    except KeyError:
        raise HTTPException(status_code=404, detail="Account not found")
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.post("/accounts/{account_id}/transfer")
def transfer(account_id: str, payload: TransferIn):
    try:
        manager.transfer(from_id=account_id, to_id=payload.to_account_id, amount=payload.amount)
        from_acct = manager.get_account(account_id)
        to_acct = manager.get_account(payload.to_account_id)
        return {"from": from_acct.to_dict(), "to": to_acct.to_dict()}
    except KeyError as ke:
        raise HTTPException(status_code=404, detail=str(ke))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.get("/accounts/{account_id}/transactions")
def account_transactions(account_id: str):
    try:
        acct = manager.get_account(account_id)
        return acct.get_transaction_history()
    except KeyError:
        raise HTTPException(status_code=404, detail="Account not found")


# -----------------------------
# Example: initial data (for manual testing)
# -----------------------------
if __name__ == "__main__":
    import uvicorn

    # create two example accounts when run as a script
    a = manager.create_account("Default User", initial_deposit=1000.0)
    b = manager.create_account("Counterparty", initial_deposit=500.0)
    print("Created example accounts:")
    print(a.to_dict())
    print(b.to_dict())

    uvicorn.run("banking_module:app", host="127.0.0.1", port=8000, reload=True)
