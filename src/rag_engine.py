"""RAG (Retrieval-Augmented Generation) engine for variance explanations."""

import os
from pathlib import Path
from typing import Optional, List, Dict

import pandas as pd

try:
    from langchain_community.embeddings import OpenAIEmbeddings
    from langchain_community.vectorstores import Chroma
    from langchain.text_splitter import RecursiveCharacterTextSplitter
    from langchain.schema import Document
    LANGCHAIN_AVAILABLE = True
except ImportError:
    LANGCHAIN_AVAILABLE = False


class RAGEngine:
    """RAG engine for retrieving relevant context for variance explanations."""
    
    def __init__(self, vector_store_path: Path, embedding_model: str = "text-embedding-ada-002"):
        """Initialize the RAG engine.
        
        Args:
            vector_store_path: Path to store vector embeddings
            embedding_model: OpenAI embedding model name
        """
        self.vector_store_path = Path(vector_store_path)
        self.vector_store_path.mkdir(parents=True, exist_ok=True)
        self.embedding_model = embedding_model
        self.vectorstore = None
        self._initialized = False
    
    def _ensure_initialized(self) -> bool:
        """Ensure LangChain dependencies are available.
        
        Returns:
            True if initialized successfully, False otherwise
        """
        if self._initialized:
            return True
        
        if not LANGCHAIN_AVAILABLE:
            return False
        
        try:
            embeddings = OpenAIEmbeddings(model=self.embedding_model)
            self.vectorstore = Chroma(
                persist_directory=str(self.vector_store_path),
                embedding_function=embeddings
            )
            self._initialized = True
            return True
        except Exception:
            return False
    
    def index_documents(self, df: pd.DataFrame) -> None:
        """Index historical comments for retrieval.
        
        Args:
            df: DataFrame with columns: Account, Period, Comment, Category
        """
        if not self._ensure_initialized():
            return
        
        documents = []
        for _, row in df.iterrows():
            content = f"Account: {row.get('Account', 'N/A')}, "
            content += f"Period: {row.get('Period', 'N/A')}, "
            content += f"Category: {row.get('Category', 'N/A')}. "
            content += f"Comment: {row.get('Comment', '')}"
            
            doc = Document(
                page_content=content,
                metadata={
                    "account": str(row.get("Account", "")),
                    "period": str(row.get("Period", "")),
                    "category": str(row.get("Category", "")),
                }
            )
            documents.append(doc)
        
        if documents:
            texts = [doc.page_content for doc in documents]
            embeddings = OpenAIEmbeddings(model=self.embedding_model)
            self.vectorstore = Chroma.from_texts(
                texts=texts,
                embedding=embeddings,
                persist_directory=str(self.vector_store_path)
            )
            self.vectorstore.persist()
    
    def retrieve_relevant_context(
        self, query: str, k: int = 3
    ) -> List[Dict[str, str]]:
        """Retrieve relevant context for a query.
        
        Args:
            query: The search query (e.g., variance description)
            k: Number of relevant documents to retrieve
            
        Returns:
            List of relevant context documents
        """
        if not self._ensure_initialized() or self.vectorstore is None:
            return []
        
        try:
            docs = self.vectorstore.similarity_search(query, k=k)
            return [
                {
                    "content": doc.page_content,
                    "metadata": doc.metadata
                }
                for doc in docs
            ]
        except Exception:
            return []
    
    def retrieve_by_account(self, account: str, k: int = 5) -> List[Dict[str, str]]:
        """Retrieve documents related to a specific account.
        
        Args:
            account: Account identifier
            k: Number of documents to retrieve
            
        Returns:
            List of relevant documents
        """
        return self.retrieve_relevant_context(f"Account {account}", k)
    
    def retrieve_by_category(self, category: str, k: int = 5) -> List[Dict[str, str]]:
        """Retrieve documents by category.
        
        Args:
            category: Category name
            k: Number of documents to retrieve
            
        Returns:
            List of relevant documents
        """
        return self.retrieve_relevant_context(f"Category {category}", k)
    
    def clear_index(self) -> None:
        """Clear the vector store index."""
        if self.vectorstore is not None:
            self.vectorstore.delete_collection()
            self._initialized = False
