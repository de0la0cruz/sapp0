package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	cfg "github.com/cometbft/cometbft/config"
	"github.com/cometbft/cometbft/libs/log"
	"github.com/cometbft/cometbft/node"
	"github.com/cometbft/cometbft/p2p"
	"github.com/cometbft/cometbft/privval"
	"github.com/cometbft/cometbft/proxy"
	rpc "github.com/cometbft/cometbft/rpc/client/http"
	"github.com/cometbft/cometbft/types"
)

const chainID = "sapp0-audit-1"
const rpcAddress = "http://127.0.0.1:37657"

func exists(path string) bool { _, err := os.Stat(path); return err == nil }

func serve(home string) error {
	c := cfg.DefaultConfig().SetRoot(home)
	c.Moniker = "sapp0"
	c.RPC.ListenAddress = "tcp://127.0.0.1:37657"
	c.P2P.ListenAddress = "tcp://127.0.0.1:37656"
	c.P2P.PexReactor = false
	c.P2P.MaxNumInboundPeers = 0
	c.P2P.MaxNumOutboundPeers = 0
	c.Consensus.CreateEmptyBlocks = false
	c.Consensus.TimeoutCommit = 350 * time.Millisecond
	c.Mempool.MaxTxBytes = 64
	if err := c.ValidateBasic(); err != nil {
		return err
	}
	for _, dir := range []string{home, filepath.Join(home, "config"), c.DBDir()} {
		if err := os.MkdirAll(dir, 0700); err != nil {
			return err
		}
	}
	if exists(c.GenesisFile()) && (!exists(c.PrivValidatorKeyFile()) || !exists(c.PrivValidatorStateFile()) || !exists(c.NodeKeyFile())) {
		return errors.New("existing genesis is missing validator or node state; restore the complete chain backup")
	}
	pv := privval.LoadOrGenFilePV(c.PrivValidatorKeyFile(), c.PrivValidatorStateFile())
	key, err := pv.GetPubKey()
	if err != nil {
		return err
	}
	nk, err := p2p.LoadOrGenNodeKey(c.NodeKeyFile())
	if err != nil {
		return err
	}
	if !exists(c.GenesisFile()) {
		if exists(filepath.Join(c.DBDir(), "blockstore.db")) {
			return errors.New("existing blocks lack genesis; restore the original genesis")
		}
		genesis := types.GenesisDoc{ChainID: chainID, GenesisTime: time.Now().UTC(), ConsensusParams: types.DefaultConsensusParams(),
			Validators: []types.GenesisValidator{{Address: key.Address(), PubKey: key, Power: 1}}}
		if err := genesis.SaveAs(c.GenesisFile()); err != nil {
			return err
		}
	}
	g, err := types.GenesisDocFromFile(c.GenesisFile())
	if err != nil {
		return err
	}
	if g.ChainID != chainID || len(g.Validators) != 1 || !g.Validators[0].PubKey.Equals(key) {
		return errors.New("genesis and local validator identity differ")
	}
	a, err := openApp(c.DBDir())
	if err != nil {
		return err
	}
	defer a.db.Close()
	logger := log.NewFilter(log.NewTMLogger(os.Stderr), log.AllowError())
	n, err := node.NewNode(c, pv, nk, proxy.NewLocalClientCreator(a), node.DefaultGenesisDocProviderFunc(c), cfg.DefaultDBProvider, node.DefaultMetricsProvider(c.Instrumentation), logger)
	if err != nil {
		return err
	}
	if err := n.Start(); err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	<-ctx.Done()
	if err := n.Stop(); err != nil {
		return err
	}
	n.Wait()
	return nil
}

// Verify the Merkle path and Ed25519 commit signatures against the immutable local genesis.
func proof(home, digest string) error {
	tx := types.Tx(digest)
	if !digestOnly(tx) {
		return errors.New("invalid action digest")
	}
	g, err := types.GenesisDocFromFile(filepath.Join(home, "config", "genesis.json"))
	if err != nil {
		return err
	}
	if g.ChainID != chainID || len(g.Validators) != 1 {
		return errors.New("unexpected genesis")
	}
	client, err := rpc.New(rpcAddress, "/websocket")
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	record, err := client.Tx(ctx, tx.Hash(), true)
	if err != nil {
		return err
	}
	if record.TxResult.Code != 0 || !bytes.Equal(record.Tx, tx) || !bytes.Equal(record.Proof.Data, tx) || !bytes.Equal(record.Hash, tx.Hash()) {
		return errors.New("transaction data failed verification")
	}
	commit, err := client.Commit(ctx, &record.Height)
	if err != nil {
		return err
	}
	if err := commit.SignedHeader.ValidateBasic(chainID); err != nil {
		return err
	}
	if err := record.Proof.Validate(commit.Header.DataHash); err != nil {
		return err
	}
	vals := types.NewValidatorSet([]*types.Validator{types.NewValidator(g.Validators[0].PubKey, g.Validators[0].Power)})
	if !bytes.Equal(vals.Hash(), commit.Header.ValidatorsHash) {
		return errors.New("unexpected validator set")
	}
	if err := vals.VerifyCommit(chainID, commit.Commit.BlockID, record.Height, commit.Commit); err != nil {
		return err
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]interface{}{"chain_id": chainID, "digest": digest, "tx_hash": fmt.Sprintf("%X", tx.Hash()), "height": record.Height, "block_hash": commit.Commit.BlockID.Hash.String(), "committed_at": commit.Header.Time.UTC().Format(time.RFC3339Nano), "validator": g.Validators[0].PubKey.Address().String(), "proof": "cometbft-merkle-ed25519"})
}
func main() {
	var err error
	switch {
	case len(os.Args) == 3 && os.Args[1] == "serve":
		err = serve(os.Args[2])
	case len(os.Args) == 4 && os.Args[1] == "proof":
		err = proof(os.Args[2], os.Args[3])
	default:
		err = errors.New("usage: sapp0-ledger serve HOME | proof HOME DIGEST")
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
