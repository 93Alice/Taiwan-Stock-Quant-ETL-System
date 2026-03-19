from typing import Generic, TypeVar, Type, List, Optional
from sqlalchemy.orm import Session

T = TypeVar("T")

class BaseRepository(Generic[T]):
    """
    Generic Repository 基礎類別
    提供基本的 CRUD 與 Session 管理介面
    """
    def __init__(self, session: Session, model_cls: Type[T]):
        self.session = session
        self.model_cls = model_cls

    def get_all(self) -> List[T]:
        return self.session.query(self.model_cls).all()

    def add(self, entity: T):
        self.session.add(entity)

    def add_all(self, entities: List[T]):
        self.session.add_all(entities)