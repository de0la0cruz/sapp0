package main

import (
	"context"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"sync"

	dbm "github.com/cometbft/cometbft-db"
	abci "github.com/cometbft/cometbft/abci/types"
)

// The state is a rolling digest of every accepted action digest, in consensus order.
// CometBFT's block store and transaction index preserve the complete transaction history.
type appState struct {
	height int64
	hash   []byte
}
type auditApp struct {
	abci.BaseApplication
	mu        sync.RWMutex
	db        dbm.DB
	committed appState
	staged    appState
	stagedTxs [][]byte
}

func openApp(dir string) (*auditApp, error) {
	db, err := dbm.NewDB("sapp0_state", dbm.GoLevelDBBackend, dir)
	if err != nil {
		return nil, err
	}
	data, err := db.Get([]byte("state"))
	if err != nil {
		db.Close()
		return nil, err
	}
	app := &auditApp{db: db}
	if len(data) > 0 {
		if len(data) != 8 && len(data) != 8+sha256.Size {
			db.Close()
			return nil, errors.New("invalid persisted state")
		}
		app.committed = appState{int64(binary.BigEndian.Uint64(data[:8])), data[8:]}
	}
	return app, nil
}
func digestOnly(tx []byte) bool {
	if len(tx) != 64 {
		return false
	}
	for _, c := range tx {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}
func (a *auditApp) Info(context.Context, *abci.RequestInfo) (*abci.ResponseInfo, error) {
	a.mu.RLock()
	defer a.mu.RUnlock()
	return &abci.ResponseInfo{Data: "sapp0-digest-ledger", Version: "1", AppVersion: 1, LastBlockHeight: a.committed.height, LastBlockAppHash: a.committed.hash}, nil
}
func (a *auditApp) CheckTx(_ context.Context, r *abci.RequestCheckTx) (*abci.ResponseCheckTx, error) {
	if !digestOnly(r.Tx) {
		return &abci.ResponseCheckTx{Code: 1, Log: "requires a lowercase SHA-256 hex digest"}, nil
	}
	exists, err := a.db.Has(r.Tx)
	if err != nil {
		return nil, err
	}
	if exists {
		return &abci.ResponseCheckTx{Code: 2, Log: "digest already recorded"}, nil
	}
	return &abci.ResponseCheckTx{}, nil
}
func (a *auditApp) ProcessProposal(_ context.Context, r *abci.RequestProcessProposal) (*abci.ResponseProcessProposal, error) {
	seen := make(map[string]bool, len(r.Txs))
	for _, tx := range r.Txs {
		if !digestOnly(tx) || seen[string(tx)] {
			return &abci.ResponseProcessProposal{Status: abci.ResponseProcessProposal_REJECT}, nil
		}
		exists, err := a.db.Has(tx)
		if err != nil {
			return nil, err
		}
		if exists {
			return &abci.ResponseProcessProposal{Status: abci.ResponseProcessProposal_REJECT}, nil
		}
		seen[string(tx)] = true
	}
	return &abci.ResponseProcessProposal{Status: abci.ResponseProcessProposal_ACCEPT}, nil
}
func (a *auditApp) FinalizeBlock(_ context.Context, r *abci.RequestFinalizeBlock) (*abci.ResponseFinalizeBlock, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	h := a.committed.hash
	results := make([]*abci.ExecTxResult, 0, len(r.Txs))
	for _, tx := range r.Txs {
		if !digestOnly(tx) {
			return nil, fmt.Errorf("non-digest transaction at height %d", r.Height)
		}
		sum := sha256.New()
		sum.Write(h)
		sum.Write(tx)
		h = sum.Sum(nil)
		results = append(results, &abci.ExecTxResult{})
	}
	a.staged = appState{r.Height, h}
	a.stagedTxs = r.Txs
	return &abci.ResponseFinalizeBlock{TxResults: results, AppHash: h}, nil
}
func (a *auditApp) Commit(context.Context, *abci.RequestCommit) (*abci.ResponseCommit, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	data := make([]byte, 8+len(a.staged.hash))
	binary.BigEndian.PutUint64(data, uint64(a.staged.height))
	copy(data[8:], a.staged.hash)
	batch := a.db.NewBatch()
	defer batch.Close()
	for _, tx := range a.stagedTxs {
		if err := batch.Set(tx, data[:8]); err != nil {
			return nil, err
		}
	}
	if err := batch.Set([]byte("state"), data); err != nil {
		return nil, err
	}
	if err := batch.WriteSync(); err != nil {
		return nil, err
	}
	a.stagedTxs = nil
	a.committed = a.staged
	return &abci.ResponseCommit{}, nil
}
