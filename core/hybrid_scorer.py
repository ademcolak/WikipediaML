#!/usr/bin/env python3
"""
Hybrid Scorer for Wikipedia Navigation
Combines MLP predictions, cosine similarity, and hub scores for optimal navigation.
"""

import torch
import numpy as np
from pathlib import Path
from typing import List, Tuple, Optional
import pickle
import sys

from models.mlp_scorer import create_mlp_scorer


def infer_mlp_architecture(state_dict: dict) -> Tuple[int, Tuple[int, ...]]:
    """
    Infer (embedding_dim, hidden_dims) of a basic MLPScorer from its state dict.

    Lets checkpoints trained with a non-default (e.g. small, synthetic) architecture
    be loaded without hard-coding 384 / (512, 256, 128).
    """
    linear_weights = [
        v for k, v in state_dict.items()
        if k.startswith('network.') and k.endswith('.weight') and v.dim() == 2
    ]
    if not linear_weights:
        raise ValueError("State dict does not look like an MLPScorer checkpoint")
    embedding_dim = linear_weights[0].shape[1] // 3
    hidden_dims = tuple(int(w.shape[0]) for w in linear_weights[:-1])
    return embedding_dim, hidden_dims


class HybridScorer:
    """
    Hybrid scoring system that combines multiple heuristics:
    - MLP neural network predictions
    - Cosine similarity between embeddings
    - Hub scores (in-degree) for distant targets
    """
    
    def __init__(
        self,
        model_path: Optional[Path],
        embeddings: np.ndarray,
        graph_stats: dict,
        device: str = 'cuda' if torch.cuda.is_available() else 'cpu',
        alpha: float = 0.6,  # Weight for MLP score
        beta: float = 0.3,   # Weight for cosine similarity
        gamma: float = 0.1,  # Weight for hub score
        model: Optional[torch.nn.Module] = None
    ):
        """
        Initialize hybrid scorer.
        
        Args:
            model_path: Path to trained MLP model (may be None if ``model`` is given)
            embeddings: Page embeddings array
            graph_stats: Graph statistics including in-degrees
            device: Device for model inference
            alpha: Weight for MLP distance prediction
            beta: Weight for cosine similarity
            gamma: Weight for hub score
            model: Ready-made MLP scorer. If given, nothing is loaded from disk
                (used by tests and synthetic benchmarks).
        """
        self.device = device
        self.embeddings = embeddings
        self.graph_stats = graph_stats
        
        # Weights for hybrid scoring
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        
        if model is not None:
            self.model = model
        elif model_path is not None:
            # Load trained MLP model; architecture is read from the checkpoint
            checkpoint = torch.load(model_path, map_location=device)
            state_dict = checkpoint['model_state_dict']
            embedding_dim, hidden_dims = infer_mlp_architecture(state_dict)
            if embedding_dim != embeddings.shape[1]:
                raise ValueError(
                    f"Model expects embedding_dim={embedding_dim} but embeddings have "
                    f"dim={embeddings.shape[1]}"
                )
            self.model = create_mlp_scorer(
                model_type="basic",
                embedding_dim=embedding_dim,
                hidden_dims=hidden_dims,
                dropout=0.2
            )
            self.model.load_state_dict(state_dict)
        else:
            raise ValueError("Either model_path or model must be provided")
        
        self.model.to(device)
        self.model.eval()
        
        # Precompute normalized hub scores if available
        self.hub_scores = None
        if 'in_degrees' in graph_stats:
            in_degrees = np.array(graph_stats['in_degrees'])
            # Normalize to [0, 1]
            max_degree = in_degrees.max()
            self.hub_scores = in_degrees / max_degree if max_degree > 0 else in_degrees
    
    def cosine_similarity(
        self,
        embedding1: np.ndarray,
        embedding2: np.ndarray
    ) -> float:
        """
        Calculate cosine similarity between two embeddings.
        
        Args:
            embedding1: First embedding
            embedding2: Second embedding
            
        Returns:
            Cosine similarity score [0, 1]
        """
        dot_product = np.dot(embedding1, embedding2)
        norm1 = np.linalg.norm(embedding1)
        norm2 = np.linalg.norm(embedding2)
        
        if norm1 == 0 or norm2 == 0:
            return 0.0
        
        similarity = dot_product / (norm1 * norm2)
        # Convert from [-1, 1] to [0, 1]
        return (similarity + 1) / 2
    
    def predict_mlp_distance(
        self,
        start_idx: int,
        target_idx: int,
        candidate_idx: int
    ) -> float:
        """
        Predict distance using MLP model.
        
        Args:
            start_idx: Current page index
            target_idx: Target page index
            candidate_idx: Candidate link index
            
        Returns:
            Predicted distance
        """
        with torch.no_grad():
            start_emb = torch.tensor(
                self.embeddings[start_idx],
                dtype=torch.float32
            ).unsqueeze(0).to(self.device)
            
            target_emb = torch.tensor(
                self.embeddings[target_idx],
                dtype=torch.float32
            ).unsqueeze(0).to(self.device)
            
            candidate_emb = torch.tensor(
                self.embeddings[candidate_idx],
                dtype=torch.float32
            ).unsqueeze(0).to(self.device)
            
            distance = self.model(start_emb, target_emb, candidate_emb)
            return distance.cpu().item()
    
    def get_hub_score(self, page_idx: int) -> float:
        """
        Get normalized hub score for a page.
        
        Args:
            page_idx: Page index
            
        Returns:
            Hub score [0, 1]
        """
        if self.hub_scores is None:
            return 0.0
        
        if page_idx < 0 or page_idx >= len(self.hub_scores):
            return 0.0
        
        return float(self.hub_scores[page_idx])
    
    def score_candidate(
        self,
        start_idx: int,
        target_idx: int,
        candidate_idx: int,
        current_depth: int = 0,
        max_depth: int = 10
    ) -> float:
        """
        Score a candidate link using hybrid heuristic.
        
        Args:
            start_idx: Current page index
            target_idx: Target page index
            candidate_idx: Candidate link index
            current_depth: Current search depth
            max_depth: Maximum expected depth
            
        Returns:
            Hybrid score (lower is better for A* search)
        """
        # 1. MLP distance prediction
        mlp_distance = self.predict_mlp_distance(start_idx, target_idx, candidate_idx)
        
        # 2. Cosine similarity (convert to distance: 1 - similarity)
        candidate_emb = self.embeddings[candidate_idx]
        target_emb = self.embeddings[target_idx]
        similarity = self.cosine_similarity(candidate_emb, target_emb)
        cosine_distance = 1.0 - similarity
        
        # 3. Hub score (for distant targets, prefer hubs)
        hub_score = self.get_hub_score(candidate_idx)
        
        # Adjust hub weight based on estimated distance
        # If target seems far, increase hub importance
        if mlp_distance > 5:
            gamma_adjusted = self.gamma * 2.0
        else:
            gamma_adjusted = self.gamma
        
        # Combine scores (lower is better)
        # Hub score is inverted (1 - hub) because we want to prefer hubs
        hybrid_score = (
            self.alpha * mlp_distance +
            self.beta * cosine_distance +
            gamma_adjusted * (1.0 - hub_score)
        )
        
        return hybrid_score
    
    def score_candidates_array(
        self,
        start_idx: int,
        target_idx: int,
        candidate_indices,
        current_depth: int = 0,
        batch_size: int = 8192
    ) -> np.ndarray:
        """
        Score many candidates of one page in a single (chunked) model call.
        
        Same formula as ``score_candidate`` but vectorised: one forward pass per
        ``batch_size`` candidates instead of one per candidate.
        
        Args:
            start_idx: Current page index
            target_idx: Target page index
            candidate_indices: Candidate indices (list or array)
            current_depth: Current search depth (unused, kept for API symmetry)
            batch_size: Max candidates per forward pass
            
        Returns:
            Array of scores aligned with ``candidate_indices`` (lower is better)
        """
        cand = np.asarray(candidate_indices, dtype=np.int64)
        if cand.size == 0:
            return np.zeros(0, dtype=np.float64)
        
        cand_emb = np.asarray(self.embeddings[cand], dtype=np.float32)
        target_emb = np.asarray(self.embeddings[target_idx], dtype=np.float32)
        start_emb = np.asarray(self.embeddings[start_idx], dtype=np.float32)
        
        # 1. MLP distance prediction (batched)
        mlp_parts = []
        with torch.no_grad():
            start_t = torch.from_numpy(start_emb).to(self.device)
            target_t = torch.from_numpy(target_emb).to(self.device)
            for lo in range(0, len(cand), batch_size):
                chunk = torch.from_numpy(cand_emb[lo:lo + batch_size]).to(self.device)
                n = chunk.shape[0]
                out = self.model(
                    start_t.unsqueeze(0).expand(n, -1),
                    target_t.unsqueeze(0).expand(n, -1),
                    chunk
                )
                mlp_parts.append(out.reshape(-1).cpu().numpy())
        mlp_distance = np.concatenate(mlp_parts).astype(np.float64)
        
        # 2. Cosine distance (same [0, 1] mapping as cosine_similarity)
        cand64 = cand_emb.astype(np.float64)
        target64 = target_emb.astype(np.float64)
        norms = np.linalg.norm(cand64, axis=1) * np.linalg.norm(target64)
        dots = cand64 @ target64
        similarity = np.zeros(len(cand), dtype=np.float64)
        nonzero = norms > 0
        similarity[nonzero] = (dots[nonzero] / norms[nonzero] + 1.0) / 2.0
        cosine_distance = 1.0 - similarity
        
        # 3. Hub score
        if self.hub_scores is None:
            hub = np.zeros(len(cand), dtype=np.float64)
        else:
            valid = (cand >= 0) & (cand < len(self.hub_scores))
            hub = np.zeros(len(cand), dtype=np.float64)
            hub[valid] = np.asarray(self.hub_scores)[cand[valid]]
        
        gamma_adjusted = np.where(mlp_distance > 5, self.gamma * 2.0, self.gamma)
        
        return (
            self.alpha * mlp_distance +
            self.beta * cosine_distance +
            gamma_adjusted * (1.0 - hub)
        )
    
    def score_candidates_batch(
        self,
        start_idx: int,
        target_idx: int,
        candidate_indices: List[int],
        current_depth: int = 0
    ) -> List[Tuple[int, float]]:
        """
        Score multiple candidates efficiently (single batched model call).
        
        Args:
            start_idx: Current page index
            target_idx: Target page index
            candidate_indices: List of candidate indices
            current_depth: Current search depth
            
        Returns:
            List of (candidate_idx, score) tuples sorted by score
        """
        scores = self.score_candidates_array(
            start_idx, target_idx, candidate_indices, current_depth
        )
        # Stable sort: ties keep the input order (same as the old per-item loop)
        order = np.argsort(scores, kind='stable')
        return [(int(candidate_indices[i]), float(scores[i])) for i in order]
    
    def get_best_candidates(
        self,
        start_idx: int,
        target_idx: int,
        candidate_indices: List[int],
        top_k: int = 10,
        current_depth: int = 0
    ) -> List[int]:
        """
        Get top-k best candidates.
        
        Args:
            start_idx: Current page index
            target_idx: Target page index
            candidate_indices: List of candidate indices
            top_k: Number of top candidates to return
            current_depth: Current search depth
            
        Returns:
            List of top-k candidate indices
        """
        scored_candidates = self.score_candidates_batch(
            start_idx,
            target_idx,
            candidate_indices,
            current_depth
        )
        
        # Return top-k candidates
        return [idx for idx, _ in scored_candidates[:top_k]]


def load_hybrid_scorer(
    model_path: Path,
    embeddings_dir: Path,
    graph_dir: Path,
    **kwargs
) -> HybridScorer:
    """
    Load hybrid scorer with all required data.
    
    Args:
        model_path: Path to trained MLP model
        embeddings_dir: Directory containing embeddings
        graph_dir: Directory containing graph data
        **kwargs: Additional arguments for HybridScorer
        
    Returns:
        Initialized HybridScorer
    """
    # Load embeddings
    embeddings_file = embeddings_dir / "embeddings.npy"
    embeddings = np.load(embeddings_file)
    
    # Load graph statistics
    stats_file = graph_dir / "graph_statistics.json"
    import json
    with open(stats_file, 'r') as f:
        graph_stats = json.load(f)

    # Per-page in-degrees (hub score) live next to the stats, see build_adjacency_map.py
    in_degrees_file = graph_dir / "in_degrees.npy"
    if in_degrees_file.exists():
        graph_stats['in_degrees'] = np.load(in_degrees_file)
    elif 'in_degrees' not in graph_stats:
        # stderr, ASCII: callers print results on stdout and Windows consoles choke on emoji
        print(f"WARNING: {in_degrees_file} not found; hub score is disabled. "
              "Rebuild the graph with build_adjacency_map.py to enable it.", file=sys.stderr)

    # Optional fingerprint check (if metadata exists)
    meta_file = embeddings_dir / "embedding_metadata.pkl"
    if meta_file.exists():
        try:
            with open(meta_file, "rb") as f:
                meta = pickle.load(f)
            graph_fp = graph_stats.get("pages_fingerprint")
            embed_fp = meta.get("pages_fingerprint")
            if graph_fp and embed_fp and graph_fp != embed_fp:
                print("⚠️  WARNING: Embeddings/graph fingerprint mismatch detected.")
        except Exception as e:
            print(f"⚠️  Warning: Could not read embedding metadata ({e})")
    
    # Create scorer
    scorer = HybridScorer(
        model_path=model_path,
        embeddings=embeddings,
        graph_stats=graph_stats,
        **kwargs
    )
    
    return scorer


if __name__ == "__main__":
    # Test the hybrid scorer
    print("Testing Hybrid Scorer...")
    
    model_path = Path("models/checkpoints/mlp_scorer_best.pt")
    embeddings_dir = Path("data/embeddings")
    graph_dir = Path("data/graph")
    
    if model_path.exists() and embeddings_dir.exists() and graph_dir.exists():
        scorer = load_hybrid_scorer(model_path, embeddings_dir, graph_dir)
        print(f"✓ Hybrid scorer loaded successfully")
        print(f"✓ Weights: α={scorer.alpha}, β={scorer.beta}, γ={scorer.gamma}")
        
        # Test scoring
        test_candidates = [0, 1, 2, 3, 4]
        scores = scorer.score_candidates_batch(0, 100, test_candidates)
        print(f"\nTest scores for candidates {test_candidates}:")
        for idx, score in scores:
            print(f"  Candidate {idx}: {score:.4f}")
    else:
        print("✗ Required files not found. Run training pipeline first.")