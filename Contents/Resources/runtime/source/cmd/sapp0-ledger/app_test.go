package main

import (
	"bytes"
	"context"
	"testing"

	abci "github.com/cometbft/cometbft/abci/types"
)

func TestPrivateActionCommit(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	app, err := openApp(dir)
	if err != nil {
		t.Fatal(err)
	}
	tx := bytes.Repeat([]byte("a"), 64)
	for _, bad := range [][]byte{nil, []byte("arbitrary text"), bytes.Repeat([]byte("A"), 64)} {
		check, err := app.CheckTx(ctx, &abci.RequestCheckTx{Tx: bad})
		if err != nil || check.Code == 0 {
			t.Fatalf("invalid transaction accepted: %v", err)
		}
		prop, err := app.ProcessProposal(ctx, &abci.RequestProcessProposal{Txs: [][]byte{bad}})
		if err != nil || prop.Status != abci.ResponseProcessProposal_REJECT {
			t.Fatalf("invalid proposal accepted: %v", err)
		}
	}
	for _, test := range []struct {
		txs    [][]byte
		status abci.ResponseProcessProposal_ProposalStatus
	}{
		{[][]byte{tx}, abci.ResponseProcessProposal_ACCEPT},
		{[][]byte{tx, tx}, abci.ResponseProcessProposal_REJECT},
	} {
		prop, err := app.ProcessProposal(ctx, &abci.RequestProcessProposal{Txs: test.txs})
		if err != nil || prop.Status != test.status {
			t.Fatalf("unexpected proposal status: %v, %v", prop, err)
		}
	}
	result, err := app.FinalizeBlock(ctx, &abci.RequestFinalizeBlock{Height: 1, Txs: [][]byte{tx}})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := app.Commit(ctx, &abci.RequestCommit{}); err != nil {
		t.Fatal(err)
	}
	if err := app.db.Close(); err != nil {
		t.Fatal(err)
	}
	resumed, err := openApp(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer resumed.db.Close()
	info, err := resumed.Info(ctx, &abci.RequestInfo{})
	if err != nil || info.LastBlockHeight != 1 || !bytes.Equal(info.LastBlockAppHash, result.AppHash) {
		t.Fatalf("state failed restart: %v, %v", info, err)
	}
	check, err := resumed.CheckTx(ctx, &abci.RequestCheckTx{Tx: tx})
	if err != nil || check.Code != 2 {
		t.Fatalf("durable deduplication failed: %v, %v", check, err)
	}
}
