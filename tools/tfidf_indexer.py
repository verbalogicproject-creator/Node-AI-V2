#!/usr/bin/env python3
"""
TF-IDF Semantic Search - Pure Python Implementation
No sklearn dependency - implements TF-IDF from scratch

TF-IDF = Term Frequency × Inverse Document Frequency
- TF: How often term appears in document
- IDF: How rare term is across all documents
- Result: Important terms score high, common terms score low

Similarity: Cosine similarity in TF-IDF space
"""

import sqlite3
import json
import math
import re
from pathlib import Path
from typing import Dict, List, Tuple, Set
from collections import defaultdict, Counter
import numpy as np

# Default paths
DEFAULT_DB = Path(__file__).parent.parent / "flags" / "unified-kg.db"


class TFIDFIndexer:
    """
    Pure Python TF-IDF implementation for semantic search
    No sklearn - implements from mathematical definition
    """

    def __init__(self, db_path: Path = DEFAULT_DB, read_only: bool = False):
        self.db_path = db_path
        self.conn = (sqlite3.connect(Path(db_path).expanduser().resolve(strict=True).as_uri() + '?mode=ro', uri=True)
                     if read_only else sqlite3.connect(db_path))
        self.conn.row_factory = sqlite3.Row

        # Index structures
        self.documents = {}  # {node_id: text}
        self.vocabulary = set()  # All unique terms
        self.doc_freq = defaultdict(int)  # Term → number of docs containing it
        self.tf_idf_vectors = {}  # {node_id: {term: tfidf_score}}
        self.idf_scores = {}  # {term: idf_score}

        # Metadata
        self.total_docs = 0
        self.avg_doc_length = 0

    def tokenize(self, text: str) -> List[str]:
        """
        Simple tokenizer: lowercase, alphanumeric, min length 2
        """
        if not text:
            return []

        # Lowercase
        text = text.lower()

        # Split on non-alphanumeric
        tokens = re.findall(r'\b[a-z0-9]+\b', text)

        # Filter: length >= 2, not pure numbers
        tokens = [t for t in tokens if len(t) >= 2 and not t.isdigit()]

        return tokens

    def load_documents(self):
        """Load all node text from database"""
        print(f"Loading documents from {self.db_path}")

        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, name, description, type, source_kg
            FROM nodes
        """)

        nodes = cursor.fetchall()
        print(f"  Loaded {len(nodes)} nodes")

        # Combine name + description as document text
        for node in nodes:
            node_id = node['id']
            # Combine fields with weights (name is more important)
            text_parts = [
                node['name'] or '',
                node['name'] or '',  # Name twice for higher weight
                node['description'] or '',
                node['type'] or ''
            ]
            document_text = ' '.join(text_parts)

            self.documents[node_id] = document_text

        self.total_docs = len(self.documents)
        print(f"  Total documents: {self.total_docs}")

    def build_vocabulary(self):
        """Build vocabulary and document frequencies"""
        print("\nBuilding vocabulary...")

        doc_lengths = []
        for node_id, text in self.documents.items():
            tokens = self.tokenize(text)
            doc_lengths.append(len(tokens))

            # Track unique terms in this document
            unique_terms = set(tokens)
            for term in unique_terms:
                self.vocabulary.add(term)
                self.doc_freq[term] += 1

        self.avg_doc_length = sum(doc_lengths) / len(doc_lengths) if doc_lengths else 0

        print(f"  Vocabulary size: {len(self.vocabulary)} unique terms")
        print(f"  Average document length: {self.avg_doc_length:.1f} tokens")

    def compute_idf(self):
        """
        Compute IDF scores for all terms
        IDF(term) = log(N / df(term))
        where N = total documents, df = document frequency
        """
        print("\nComputing IDF scores...")

        for term in self.vocabulary:
            # IDF = log(total_docs / docs_containing_term)
            # Add 1 to avoid division by zero
            idf = math.log(self.total_docs / (self.doc_freq[term] + 1))
            self.idf_scores[term] = idf

        # Show statistics
        idf_values = list(self.idf_scores.values())
        print(f"  IDF range: {min(idf_values):.3f} to {max(idf_values):.3f}")
        print(f"  Average IDF: {sum(idf_values)/len(idf_values):.3f}")

    def compute_tf_idf(self):
        """
        Compute TF-IDF vectors for all documents
        TF(term, doc) = count(term in doc) / total_terms_in_doc
        TF-IDF(term, doc) = TF(term, doc) × IDF(term)
        """
        print("\nComputing TF-IDF vectors...")

        for node_id, text in self.documents.items():
            tokens = self.tokenize(text)
            if not tokens:
                continue

            # Term frequencies in this document
            term_counts = Counter(tokens)
            total_terms = len(tokens)

            # TF-IDF vector for this document
            tfidf_vector = {}
            for term, count in term_counts.items():
                tf = count / total_terms
                idf = self.idf_scores.get(term, 0)
                tfidf = tf * idf
                tfidf_vector[term] = tfidf

            self.tf_idf_vectors[node_id] = tfidf_vector

        print(f"  Created TF-IDF vectors for {len(self.tf_idf_vectors)} documents")

    def cosine_similarity(self, vec1: Dict[str, float], vec2: Dict[str, float]) -> float:
        """
        Compute cosine similarity between two sparse TF-IDF vectors
        cos(v1, v2) = (v1 · v2) / (||v1|| × ||v2||)
        """
        # Dot product (only for terms in both vectors)
        dot_product = sum(vec1.get(term, 0) * vec2.get(term, 0) for term in set(vec1) | set(vec2))

        # Magnitudes
        mag1 = math.sqrt(sum(score ** 2 for score in vec1.values()))
        mag2 = math.sqrt(sum(score ** 2 for score in vec2.values()))

        if mag1 == 0 or mag2 == 0:
            return 0.0

        return dot_product / (mag1 * mag2)

    def search(self, query: str, top_k: int = 10) -> List[Tuple[str, float]]:
        """
        Semantic search using TF-IDF cosine similarity
        Returns list of (node_id, similarity_score) tuples
        """
        # Tokenize query
        query_tokens = self.tokenize(query)
        if not query_tokens:
            return []

        # Build query TF-IDF vector
        query_term_counts = Counter(query_tokens)
        total_query_terms = len(query_tokens)

        query_vector = {}
        for term, count in query_term_counts.items():
            if term in self.idf_scores:
                tf = count / total_query_terms
                idf = self.idf_scores[term]
                query_vector[term] = tf * idf

        if not query_vector:
            return []

        # Compute similarity with all documents
        similarities = []
        for node_id, doc_vector in self.tf_idf_vectors.items():
            similarity = self.cosine_similarity(query_vector, doc_vector)
            if similarity > 0:
                similarities.append((node_id, similarity))

        # Sort by similarity (descending)
        similarities.sort(key=lambda x: x[1], reverse=True)

        return similarities[:top_k]

    def save_index(self):
        """
        Save TF-IDF index to database
        Store in a simple table for fast loading
        """
        print("\nSaving TF-IDF index to database...")
        cursor = self.conn.cursor()

        # Create index table if not exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tfidf_index (
                node_id TEXT PRIMARY KEY,
                tfidf_vector TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (node_id) REFERENCES nodes(id)
            )
        """)

        # Clear old index
        cursor.execute("DELETE FROM tfidf_index")

        # Insert TF-IDF vectors
        inserted = 0
        for node_id, tfidf_vector in self.tf_idf_vectors.items():
            # Convert to JSON for storage
            vector_json = json.dumps(tfidf_vector)

            cursor.execute("""
                INSERT INTO tfidf_index (node_id, tfidf_vector)
                VALUES (?, ?)
            """, (node_id, vector_json))
            inserted += 1

        # Save metadata
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tfidf_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        metadata = {
            'vocabulary_size': len(self.vocabulary),
            'total_docs': self.total_docs,
            'avg_doc_length': self.avg_doc_length,
            'idf_scores': json.dumps(self.idf_scores)  # Save IDF scores!
        }

        for key, value in metadata.items():
            cursor.execute("""
                INSERT OR REPLACE INTO tfidf_metadata (key, value)
                VALUES (?, ?)
            """, (key, str(value)))

        self.conn.commit()
        print(f"  Saved {inserted} TF-IDF vectors + IDF scores to database")

    def load_index(self):
        """Load TF-IDF index from database"""
        print("Loading TF-IDF index from database...")
        cursor = self.conn.cursor()

        # Load vectors
        cursor.execute("SELECT node_id, tfidf_vector FROM tfidf_index")
        rows = cursor.fetchall()

        for row in rows:
            node_id = row['node_id']
            tfidf_vector = json.loads(row['tfidf_vector'])
            self.tf_idf_vectors[node_id] = tfidf_vector

        # Load metadata
        cursor.execute("SELECT key, value FROM tfidf_metadata")
        metadata_rows = cursor.fetchall()

        vocab_size = 0
        for row in metadata_rows:
            key = row['key']
            value = row['value']
            if key == 'vocabulary_size':
                vocab_size = int(value)
            elif key == 'total_docs':
                self.total_docs = int(value)
            elif key == 'avg_doc_length':
                self.avg_doc_length = float(value)
            elif key == 'idf_scores':
                # Load IDF scores!
                self.idf_scores = json.loads(value)

        print(f"  Loaded {len(self.tf_idf_vectors)} TF-IDF vectors")
        print(f"  Loaded {len(self.idf_scores)} IDF scores")
        print(f"  Vocabulary: {vocab_size} terms, Docs: {self.total_docs}, Avg length: {self.avg_doc_length:.1f}")

    def build_index(self):
        """Full index building pipeline"""
        self.load_documents()
        self.build_vocabulary()
        self.compute_idf()
        self.compute_tf_idf()
        self.save_index()

    def get_stats(self) -> Dict:
        """Get index statistics"""
        return {
            'vocabulary_size': len(self.vocabulary),
            'total_documents': self.total_docs,
            'avg_doc_length': self.avg_doc_length,
            'indexed_vectors': len(self.tf_idf_vectors)
        }

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()


def main():
    """Build TF-IDF index and test search"""
    import argparse

    parser = argparse.ArgumentParser(description='TF-IDF semantic search indexer')
    parser.add_argument('--db', type=Path, default=DEFAULT_DB, help='Path to unified-kg.db')
    parser.add_argument('--build', action='store_true', help='Build TF-IDF index')
    parser.add_argument('--search', type=str, help='Search query')
    parser.add_argument('--top-k', type=int, default=10, help='Number of results')
    parser.add_argument('--stats', action='store_true', help='Show index statistics')

    args = parser.parse_args()

    indexer = TFIDFIndexer(args.db)

    try:
        if args.build:
            # Build new index
            print("="*60)
            print("BUILDING TF-IDF INDEX")
            print("="*60 + "\n")
            indexer.build_index()
            print("\n✓ Index built successfully")

        elif args.search:
            # Load index and search
            indexer.load_index()

            print(f"\nSearching for: '{args.search}'")
            results = indexer.search(args.search, args.top_k)

            if not results:
                print("  No results found")
            else:
                print(f"\nTop {len(results)} results:")
                cursor = indexer.conn.cursor()
                for rank, (node_id, similarity) in enumerate(results, 1):
                    # Get node name
                    cursor.execute("SELECT name, type FROM nodes WHERE id = ?", (node_id,))
                    row = cursor.fetchone()
                    name = row['name'] if row else node_id
                    node_type = row['type'] if row else 'unknown'

                    print(f"  {rank:2d}. {similarity:.3f} - {name} ({node_type})")

        elif args.stats:
            # Load and show stats
            indexer.load_index()
            stats = indexer.get_stats()

            print("\n" + "="*60)
            print("TF-IDF INDEX STATISTICS")
            print("="*60)
            print(f"Vocabulary size:    {stats['vocabulary_size']:,} unique terms")
            print(f"Total documents:    {stats['total_documents']:,}")
            print(f"Avg doc length:     {stats['avg_doc_length']:.1f} tokens")
            print(f"Indexed vectors:    {stats['indexed_vectors']:,}")
            print("="*60)

        else:
            parser.print_help()

    finally:
        indexer.close()


if __name__ == "__main__":
    main()
