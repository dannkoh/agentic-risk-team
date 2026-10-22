"""Multi-horizon MLP whose breach probability cannot fall as the horizon grows.

One network serves every horizon. Its first output is the logit for the shortest
horizon and each longer horizon adds a softplus increment, so for every input
p(15 min) <= p(1 h) <= p(2 h) <= p(4 h). The label has the same property: once
the boundary is reached within a horizon, it has been reached within every
longer one. Two ablations share the body and settings: unconstrained heads
('free') and one network per horizon ('separate').

Configuration search, early stopping and temperature use the validation block;
scores are written for the development-test block only.
"""
import argparse
import copy
import json
import time

import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.metrics import brier_score_loss, roc_auc_score
import torch
from torch import nn

from .baselines import EPS, input_sets, load, load_extra, room_violations, write_scores

SEARCH = [dict(width=w, depth=d, dropout=0.1) for w in (128, 256) for d in (2, 3)]
TRAINING = dict(lr=1e-3, weight_decay=1e-4, batch=2048, max_epochs=40, patience=4)


class HorizonMLP(nn.Module):
    def __init__(self, inputs, outputs, *, width, depth, dropout, monotone):
        super().__init__()
        layers, size = [], inputs
        for _ in range(depth):
            layers += [nn.Linear(size, width), nn.ReLU(), nn.Dropout(dropout)]
            size = width
        self.body = nn.Sequential(*layers)
        self.head = nn.Linear(size, outputs)
        self.monotone = monotone

    def forward(self, x):
        raw = self.head(self.body(x))
        if not self.monotone:
            return raw
        steps = nn.functional.softplus(raw[:, 1:])
        return torch.cumsum(torch.cat([raw[:, :1], steps], dim=1), dim=1)


class Separate(nn.Module):
    """Single-horizon networks evaluated side by side."""
    def __init__(self, networks):
        super().__init__()
        self.networks = nn.ModuleList(networks)

    def forward(self, x):
        return torch.cat([network(x) for network in self.networks], dim=1)


class Standardiser:
    """Training-block mean and scale; standardised values are clipped to +-10."""
    def __init__(self, frame, inputs):
        values = frame[inputs].to_numpy(np.float64)
        self.inputs, self.mean, self.std = inputs, values.mean(axis=0), values.std(axis=0) + 1e-8

    def __call__(self, frame):
        x = (frame[self.inputs].to_numpy(np.float64) - self.mean) / self.std
        return torch.from_numpy(np.clip(x, -10, 10).astype(np.float32))


@torch.no_grad()
def logits(model, x, batch=65_536):
    model.eval()
    return torch.cat([model(x[i:i + batch]) for i in range(0, len(x), batch)])


def weighted_bce(z, y, w):
    """Binary cross-entropy averaged over horizons, with one weight per row (shape n x 1)."""
    return (nn.functional.binary_cross_entropy_with_logits(z, y, reduction='none') * w).sum() / (w.sum() * y.shape[1])


def mean_loss(model, x, y, w):
    return float(weighted_bce(logits(model, x), y, w))


def fit(model, x, y, w, *, lr, weight_decay, batch, max_epochs, patience, seed):
    """AdamW on weighted mean binary cross-entropy over horizons; keeps the best validation epoch."""
    generator = torch.Generator().manual_seed(seed)
    optimiser = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    best, state, best_epoch, stale = np.inf, None, 0, 0
    for epoch in range(1, max_epochs + 1):
        model.train()
        order = torch.randperm(len(x['train']), generator=generator)
        for start in range(0, len(order), batch):
            rows = order[start:start + batch]
            optimiser.zero_grad()
            weighted_bce(model(x['train'][rows]), y['train'][rows], w['train'][rows]).backward()
            optimiser.step()
        loss = mean_loss(model, x['validation'], y['validation'], w['validation'])
        if loss < best - 1e-5:
            best, state, best_epoch, stale = loss, copy.deepcopy(model.state_dict()), epoch, 0
        else:
            stale += 1
            if stale >= patience:
                break
    model.load_state_dict(state)
    return best, best_epoch


def temperature(z, y, w):
    """One temperature shared by all horizons, so dividing the logits keeps their order."""
    z, y, w = z.double(), y.double(), w.double()

    def loss(log_t):
        return float(weighted_bce(z / np.exp(log_t), y, w))
    return float(np.exp(minimize_scalar(loss, bounds=(-3, 3), method='bounded').x))


def probabilities(z):
    return np.clip(torch.sigmoid(z).numpy(), EPS, 1 - EPS)


def run(rows_dir, out, *, threads, seed, quick=False, extra=None, train_extra=None):
    torch.set_num_threads(threads)
    manifest, parts = load(rows_dir, train_extra=train_extra)
    frames = dict(development_test=parts['development_test'], **load_extra(extra))
    horizons = manifest['horizons_minutes']
    inputs = input_sets(manifest)['all']
    labels = [f'y_h{h}' for h in horizons]
    scale = Standardiser(parts['train'], inputs)
    x = {k: scale(v) for k, v in parts.items()}
    y = {k: torch.from_numpy(v[labels].to_numpy(np.float32, copy=True)) for k, v in parts.items()}
    w = {k: torch.from_numpy(v['weight'].to_numpy(np.float32, copy=True))[:, None] for k, v in parts.items()}
    training = dict(TRAINING, max_epochs=2) if quick else TRAINING
    search = SEARCH[:1] if quick else SEARCH
    notes = dict(inputs=len(inputs), horizons=horizons, training=training, search=[], temperature={},
                 training_rows={k: dict(rows=len(v), real=int((v['weight'] != 1).sum())) for k, v in parts.items()},
                 validation_loss={}, room_violations={}, seeds=[])

    def train(config, *, monotone, seed, outputs=len(horizons), target=None):
        torch.manual_seed(seed)
        model = HorizonMLP(len(inputs), outputs, monotone=monotone, **config)
        started = time.time()
        loss, epochs = fit(model, x, target or y, w, seed=seed, **training)
        return model, dict(config, validation_loss=loss, epochs=epochs, seconds=time.time() - started)

    # Small registered search on the monotone model; validation loss picks the configuration.
    best = None
    for config in search:
        model, record = train(config, monotone=True, seed=seed)
        notes['search'].append(record)
        print('search', record, flush=True)
        if best is None or record['validation_loss'] < best[1]['validation_loss']:
            best = (model, record, config)
    config = notes['config'] = best[2]

    variants = dict(MLP_monotone=best[0])
    variants['MLP_free'], record = train(config, monotone=False, seed=seed)
    print('free', record, flush=True)
    networks = []
    for k in range(len(horizons)):
        network, record = train(config, monotone=False, seed=seed, outputs=1,
                                target={s: v[:, k:k + 1] for s, v in y.items()})
        print('separate', horizons[k], record, flush=True)
        networks.append(network)
    variants['MLP_separate'] = Separate(networks)

    test = parts['development_test']
    scores = {frame: {} for frame in frames}
    for name, model in variants.items():
        t = notes['temperature'][name] = temperature(logits(model, x['validation']), y['validation'], w['validation'])
        notes['validation_loss'][name] = mean_loss(model, x['validation'], y['validation'], w['validation'])
        for frame_name, frame in frames.items():
            z = logits(model, x['development_test'] if frame_name == 'development_test' else scale(frame))
            for k, h in enumerate(horizons):
                if name == 'MLP_monotone':
                    scores[frame_name][f'{name}__h{h}'] = probabilities(z[:, k])
                scores[frame_name][f'{name}_temp__h{h}'] = probabilities(z[:, k] / t)
        for k, h in enumerate(horizons):
            notes['room_violations'][f'{name}__h{h}'] = room_violations(
                lambda f, k=k, model=model: torch.sigmoid(logits(model, scale(f))[:, k]).numpy(), test, inputs)

    # Seed spread of the chosen monotone model, reported alongside the main scores.
    for other_seed in ([] if quick else [seed + 1, seed + 2]):
        model, record = train(config, monotone=True, seed=other_seed)
        p = probabilities(logits(model, x['development_test']))
        record['development_test'] = {h: dict(auroc=roc_auc_score(y['development_test'][:, k], p[:, k]),
                                              brier=brier_score_loss(y['development_test'][:, k], p[:, k]))
                                      for k, h in enumerate(horizons)}
        notes['seeds'].append(dict(seed=other_seed, **record))
        print('seed', other_seed, record['development_test'], flush=True)

    write_scores(out, frames, horizons, scores, notes)
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--rows', required=True, help='Output folder of pretrade.rows.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--seed', type=int, default=20261021)
    parser.add_argument('--quick', action='store_true', help='One configuration, two epochs, no extra seeds.')
    parser.add_argument('--extra', nargs='*', default=[], help='Extra row sets to score, as name=rows.parquet.')
    parser.add_argument('--train-extra', help='Real-book rows whose train/validation blocks join training, weighted equally.')
    args = parser.parse_args()
    notes = run(args.rows, args.out, threads=args.threads, seed=args.seed, quick=args.quick, extra=args.extra,
                train_extra=args.train_extra)
    print(json.dumps({k: notes[k] for k in ('config', 'temperature', 'validation_loss', 'room_violations')},
                     indent=2, default=float))


if __name__ == '__main__':
    main()
